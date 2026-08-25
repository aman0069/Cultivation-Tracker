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
        for table, column, definition in (
            ("stage_events", "equipment_id", "TEXT"),
            ("raw_sensor_readings", "light_state", "TEXT"),
            ("raw_sensor_readings", "photoperiod", "TEXT"),
            ("raw_sensor_readings", "door_state", "TEXT"),
            ("raw_sensor_readings", "fan_state", "TEXT"),
            ("raw_sensor_readings", "humidifier_state", "TEXT"),
            ("raw_sensor_readings", "exhaust_state", "TEXT"),
            ("raw_sensor_readings", "data_source", "TEXT NOT NULL DEFAULT 'sensor'"),
        ):
            try:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            except sqlite3.OperationalError as error:
                if "duplicate column name" not in str(error):
                    raise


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
                (equipment_id, sensor_entity, recorded_at, temperature_c, rh_pct, co2_ppm, light_lux,
                 light_state, photoperiod, door_state, fan_state, humidifier_state, exhaust_state,
                 raw_value, batch_id, jar_id, data_source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                ("ha_snapshot", "cultivation_transfer", occurred_at,
                 numeric(snapshot.get("temperature_c")), numeric(snapshot.get("relative_humidity_pct")),
                 numeric(snapshot.get("co2_ppm")), numeric(snapshot.get("light_lux")),
                 snapshot.get("light_state"), snapshot.get("photoperiod"), snapshot.get("door"),
                 snapshot.get("fan"), snapshot.get("humidifier"), snapshot.get("exhaust"),
                 json.dumps(snapshot), batch_id, record_id if jar else None, "sensor"))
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
                with connection() as db:
                        batches = db.execute("SELECT COUNT(*) FROM batch_master").fetchone()[0]
                        jars = db.execute("SELECT COUNT(*) FROM jar_master").fetchone()[0]
                        events = db.execute("SELECT COUNT(*) FROM stage_events").fetchone()[0]
                        recent = db.execute("SELECT batch_id, jar_id, stage, occurred_at, operator FROM stage_events ORDER BY occurred_at DESC LIMIT 8").fetchall()
                rows = "".join(
                        f"<tr><td>{html.escape(str(row['batch_id']))}</td><td>{html.escape(str(row['jar_id'] or '-'))}</td>"
                        f"<td><span class='stage'>{html.escape(str(row['stage']))}</span></td><td>{html.escape(str(row['occurred_at']))}</td>"
                        f"<td>{html.escape(str(row['operator']))}</td></tr>" for row in recent
                ) or "<tr><td colspan='5' class='muted'>No events recorded yet.</td></tr>"
                content = f"""
                <header><div><p class='eyebrow'>HOME ASSISTANT OS / CULTIVATION</p><h1>Cultivation Tracker</h1><p class='subtitle'>A quiet, auditable record of every batch, jar, and stage change.</p></div><div class='health'><span></span> App online</div></header>
                <section class='stats'><div><strong>{batches}</strong><span>Batches</span></div><div><strong>{jars}</strong><span>Jars</span></div><div><strong>{events}</strong><span>Stage events</span></div><div><strong>{html.escape(str(config.get('review_window_hours', 72)))}</strong><span>Review window (h)</span></div></section>
                <main class='grid'>
                    <section class='panel transfer'><div class='panel-head'><div><p class='eyebrow'>FAST ACTION</p><h2>Transfer dark to light</h2></div><span class='badge'>Confirmation required</span></div>
                        <form id='transfer-form'>
                            <label>Batch or jar ID<input name='batch_or_jar_id' placeholder='Scan or enter AC-20260821-01-J001' required></label>
                            <div class='two'><label>Operator<input name='operator' value='{html.escape(str(config.get('default_operator', '')))}' required></label><label>Occurred at<input name='occurred_at' type='datetime-local' required></label></div>
                            <div class='two'><label>Source location<input name='source_location' placeholder='Dark chamber / shelf' required></label><label>Destination<input name='destination_location' placeholder='Fruiting chamber' required></label></div>
                            <div class='two'><label>Rack position<input name='shelf_position' placeholder='Rack 2 / Shelf B'></label><label>Colonization %<input name='colonization_pct' type='number' min='0' max='100' step='1'></label></div>
                            <label>Reason or criteria<input name='reason' placeholder='Fully colonized, no contamination' required></label>
                            <label>Notes<textarea name='notes' rows='2' placeholder='Optional unusual observation'></textarea></label>
                            <label class='check'><input name='confirm' type='checkbox' required> I verified the selected batch or jar before recording.</label>
                            <button type='submit'>Record transfer</button><p id='transfer-result' class='result'></p>
                        </form>
                    </section>
                    <section class='panel lookup'><div class='panel-head'><div><p class='eyebrow'>SCAN / LOOK UP</p><h2>Open a record</h2></div><span class='qr'>QR</span></div>
                        <form id='lookup-form'><label>Opaque batch or jar ID<input name='record_id' placeholder='AC-20260821-01-J001' required></label><button class='secondary' type='submit'>Open record</button></form>
                        <div class='hint'>QR labels should contain only the local record URL and opaque ID. The selected record is always shown before an action is recorded.</div>
                    </section>
                    <section class='panel recent'><div class='panel-head'><div><p class='eyebrow'>AUDIT TRAIL</p><h2>Recent events</h2></div><a href='/api/health'>Health JSON</a></div><div class='table-wrap'><table><thead><tr><th>Batch</th><th>Jar</th><th>Stage</th><th>Time</th><th>Operator</th></tr></thead><tbody>{rows}</tbody></table></div></section>
                </main>
                <script>
                const form = document.querySelector('#transfer-form');
                form.querySelector('[name=occurred_at]').value = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0,16);
                form.addEventListener('submit', async (event) => {{ event.preventDefault(); const data = Object.fromEntries(new FormData(form)); data.stage='transferred_to_light'; data.data_source='manual_entry'; data.occurred_at = new Date(data.occurred_at).toISOString(); data.colonization_pct = data.colonization_pct ? Number(data.colonization_pct) : null; delete data.confirm; const response = await fetch('/api/events', {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(data)}}); const result = await response.json(); const output = document.querySelector('#transfer-result'); output.textContent = response.ok ? 'Transfer recorded. Event #' + result.event_id : result.error; output.className = response.ok ? 'result success' : 'result error'; if (response.ok) setTimeout(() => location.reload(), 900); }});
                document.querySelector('#lookup-form').addEventListener('submit', (event) => {{ event.preventDefault(); location.href = '/record/' + encodeURIComponent(new FormData(event.target).get('record_id')); }});
                </script>"""
                self.html_page("Cultivation Tracker", content)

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
        style = """<style>:root{color-scheme:light;--ink:#17231f;--muted:#6b7771;--line:#d9e1dc;--paper:#f5f7f2;--panel:#fff;--green:#176b4b;--mint:#dcefe5;--amber:#f2b84b}*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px ui-sans-serif,system-ui,-apple-system,sans-serif}header,main,.stats{max-width:1100px;margin:auto}header{display:flex;justify-content:space-between;align-items:flex-start;padding:42px 24px 28px}h1{font:700 clamp(2rem,5vw,3.6rem)/1.05 Georgia,serif;margin:5px 0 10px;letter-spacing:-1px}h2{font:700 1.35rem Georgia,serif;margin:4px 0}.subtitle{color:var(--muted);margin:0}.eyebrow{color:var(--green);font-size:.7rem;font-weight:800;letter-spacing:1.5px;margin:0}.health{border:1px solid var(--line);border-radius:999px;padding:9px 13px;background:#fff;color:var(--green);font-weight:700}.health span{display:inline-block;width:8px;height:8px;border-radius:50%;background:#38a169;margin-right:6px}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line);border:1px solid var(--line);margin-bottom:22px}.stats div{background:#fff;padding:18px 20px}.stats strong,.stats span{display:block}.stats strong{font-size:1.8rem}.stats span{color:var(--muted);font-size:.8rem;margin-top:3px}.grid{display:grid;grid-template-columns:1.3fr .7fr;gap:18px;padding:0 24px 48px}.panel{background:var(--panel);border:1px solid var(--line);padding:24px;box-shadow:0 8px 24px #2047330b}.transfer{grid-row:span 2}.recent{grid-column:1/-1}.panel-head{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:22px}.badge,.qr,.stage{background:var(--mint);color:var(--green);font-size:.72rem;font-weight:800;padding:6px 9px;border-radius:4px}.qr{font-size:.8rem}.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}label{display:block;font-size:.8rem;font-weight:700;margin:0 0 13px}input,textarea{display:block;width:100%;border:1px solid var(--line);background:#fbfcfa;padding:11px;margin-top:6px;font:inherit;color:var(--ink);border-radius:3px}textarea{resize:vertical}.check{display:flex;align-items:center;gap:8px}.check input{width:auto;margin:0}button{border:0;background:var(--green);color:#fff;padding:12px 16px;font-weight:800;cursor:pointer;border-radius:3px}.secondary{background:var(--ink)}.hint,.muted,.result{color:var(--muted);font-size:.85rem;line-height:1.5;margin-top:18px}.success{color:var(--green)}.error{color:#a33}.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:.82rem}th,td{text-align:left;padding:11px;border-bottom:1px solid var(--line);white-space:nowrap}th{color:var(--muted);font-size:.7rem;text-transform:uppercase;letter-spacing:.8px}a{color:var(--green);font-weight:700}@media(max-width:700px){header{padding:28px 16px;display:block}.health{display:inline-block;margin-top:20px}.stats{margin-left:16px;margin-right:16px;grid-template-columns:1fr 1fr}.grid{display:block;padding:0 16px 32px}.panel{margin-bottom:16px}.two{grid-template-columns:1fr}}
    </style>"""
        body = f"<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title>{style}</head><body>{content}</body></html>".encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    initialize()
    ThreadingHTTPServer(("0.0.0.0", 8099), Handler).serve_forever()
