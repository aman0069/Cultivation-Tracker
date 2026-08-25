from __future__ import annotations

import html
import json
import os
import sqlite3
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DATABASE_FILE = os.environ.get("CULTIVATION_DATABASE_FILE", "/data/cultivation.db")
CONFIG_FILE = os.environ.get("CULTIVATION_CONFIG_FILE", "/data/config.json")
SCHEMA_FILE = Path("/app/schema.sql")
VALID_STAGES = {
    "autoclaved", "inoculated", "dark_incubation", "transferred_to_light",
    "primordia", "fruiting", "harvested", "dried", "packaged", "discarded", "contaminated",
}


def connection() -> sqlite3.Connection:
    db = sqlite3.connect(DATABASE_FILE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize() -> None:
    with connection() as db:
        db.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))


def app_config() -> dict:
    try:
        return json.loads(Path(CONFIG_FILE).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"qr_base_url": "/local_cultivation/record", "review_window_hours": 72}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_for(db: sqlite3.Connection, record_id: str) -> dict | None:
    jar = db.execute("SELECT * FROM jar_master WHERE jar_id = ?", (record_id,)).fetchone()
    if jar:
        batch = db.execute("SELECT * FROM batch_master WHERE batch_id = ?", (jar["batch_id"],)).fetchone()
        return {"type": "jar", "record": dict(jar), "batch": dict(batch) if batch else None,
                "events": event_rows(db, jar["batch_id"], record_id)}
    batch = db.execute("SELECT * FROM batch_master WHERE batch_id = ?", (record_id,)).fetchone()
    if batch:
        return {"type": "batch", "record": dict(batch), "batch": dict(batch),
                "events": event_rows(db, record_id, None)}
    return None


def event_rows(db: sqlite3.Connection, batch_id: str, jar_id: str | None) -> list[dict]:
    if jar_id is None:
        query = "SELECT * FROM stage_events WHERE batch_id = ? ORDER BY occurred_at DESC"
        parameters = (batch_id,)
    else:
        query = "SELECT * FROM stage_events WHERE batch_id = ? AND (jar_id = ? OR jar_id IS NULL) ORDER BY occurred_at DESC"
        parameters = (batch_id, jar_id)
    return [dict(row) for row in db.execute(query, parameters).fetchall()]


def insert_event(payload: dict) -> dict:
    record_id = str(payload.get("batch_or_jar_id", "")).strip()
    stage = str(payload.get("stage", "")).strip()
    operator = str(payload.get("operator", "")).strip()
    if not record_id or not operator or stage not in VALID_STAGES:
        raise ValueError("batch_or_jar_id, operator, and a valid stage are required")
    occurred_at = payload.get("occurred_at") or now_iso()
    data_source = payload.get("data_source", "manual_entry")
    if data_source == "qr_scan_or_manual_confirmation":
        data_source = "qr_scan"
    if data_source not in {"manual_entry", "qr_scan", "sensor"}:
        raise ValueError("data_source must be manual_entry, qr_scan, or sensor")
    with connection() as db:
        jar = db.execute("SELECT batch_id FROM jar_master WHERE jar_id = ?", (record_id,)).fetchone()
        batch_id = jar["batch_id"] if jar else record_id
        if not db.execute("SELECT 1 FROM batch_master WHERE batch_id = ?", (batch_id,)).fetchone():
            raise ValueError("record does not exist; create the batch before logging events")
        db.execute(
            """INSERT INTO stage_events
            (batch_id, jar_id, stage, occurred_at, operator, source_location, destination_location,
             reason, colonization_pct, condensation_level, notes, data_source, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (batch_id, record_id if jar else None, stage, occurred_at, operator,
             payload.get("source_location"), payload.get("destination_location"), payload.get("reason"),
             payload.get("colonization_pct"), payload.get("condensation_level"), payload.get("notes"),
             data_source, now_iso()),
        )
        event_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        snapshot = payload.get("environment_snapshot")
        if snapshot:
            db.execute("""INSERT INTO raw_sensor_readings
                (equipment_id, sensor_entity, recorded_at, temperature_c, rh_pct, co2_ppm, light_lux, raw_value, batch_id, jar_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                ("ha_snapshot", "cultivation_transfer", occurred_at,
                 numeric(snapshot.get("temperature_c")), numeric(snapshot.get("relative_humidity_pct")),
                 numeric(snapshot.get("co2_ppm")), numeric(snapshot.get("light_lux")),
                 json.dumps(snapshot), batch_id, record_id if jar else None))
    return {"event_id": event_id, "batch_id": batch_id, "jar_id": record_id if jar else None,
            "stage": stage, "occurred_at": occurred_at}


def numeric(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self.send_json(200, {"ok": True, "database": DATABASE_FILE, "config": app_config()})
            return
        if path.startswith("/api/records/"):
            record_id = path.removeprefix("/api/records/")
            with connection() as db:
                result = record_for(db, record_id)
            self.send_json(200 if result else 404, result or {"error": "record not found"})
            return
        if path.startswith("/record/"):
            record_id = path.removeprefix("/record/")
            self.render_record(record_id)
            return
        self.render_index()

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/events":
            self.send_json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            result = insert_event(json.loads(self.rfile.read(length)))
            self.send_json(201, result)
        except (ValueError, json.JSONDecodeError) as error:
            self.send_json(400, {"error": str(error)})
        except sqlite3.Error as error:
            self.send_json(500, {"error": str(error)})

    def render_index(self) -> None:
        config = app_config()
        self.html_page("Cultivation Tracker", f"<h1>Cultivation Tracker</h1><p>Scan a QR label or open <code>/record/&lt;opaque-id&gt;</code>.</p><p>Review window: {html.escape(str(config.get('review_window_hours', 72)))} hours.</p>")

    def render_record(self, record_id: str) -> None:
        with connection() as db:
            result = record_for(db, record_id)
        if not result:
            self.html_page("Record not found", f"<h1>Record not found</h1><p>{html.escape(record_id)}</p>", 404)
            return
        batch = result["batch"] or {}
        events = "".join(f"<li>{html.escape(str(e['occurred_at']))}: {html.escape(str(e['stage']))} by {html.escape(str(e['operator']))}</li>" for e in result["events"])
        content = f"""<h1>{html.escape(record_id)}</h1>
<p><strong>Strain:</strong> {html.escape(str(batch.get('strain', 'missing')))}</p>
<p><strong>Current record type:</strong> {html.escape(result['type'])}</p>
<h2>Stage history</h2><ul>{events or '<li>No events yet</li>'}</ul>
<p>Use the Home Assistant dashboard to confirm and record actions.</p>"""
        self.html_page(f"Record {record_id}", content)

    def html_page(self, title: str, content: str, status: int = 200) -> None:
        body = f"<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title><style>body{{font:16px system-ui;max-width:760px;margin:2rem auto;padding:0 1rem}}h1{{color:#174a3a}}li{{margin:.6rem 0}}</style></head><body>{content}</body></html>".encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    initialize()
    ThreadingHTTPServer(("0.0.0.0", 8099), Handler).serve_forever()
