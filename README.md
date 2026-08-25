# Cultivation Tracking Starter

This workspace contains a Home Assistant OS add-on, package automations, a core-only Lovelace dashboard, a normalized SQLite schema, and a print-ready QR label generator.

## Home Assistant OS add-on

1. Add this repository as a local add-on repository in **Settings > Add-ons > Add-on store > Repositories**. For a private/local install, expose the repository through Git or copy the `addon` folder into `/addons`.
2. Install **Cultivation Tracker** from the local add-on repository and start it. Its SQLite database persists under the add-on `/data` mapping and its QR record pages are available through Supervisor ingress.
3. Copy `homeassistant/packages/cultivation.yaml` into the Home Assistant `packages` directory and enable packages in `configuration.yaml`.
4. Add `homeassistant/dashboards/cultivation.yaml` as a Lovelace dashboard resource or paste its views into an existing dashboard.
5. Replace the example environment entity IDs in the package/dashboard with the real chamber entities. Missing sensors remain unavailable and are emitted as such.
6. Have the QR scanner integration fire `cultivation_qr_scanned` with `{ "opaque_id": "AC-...-J001" }`. The dashboard deliberately requires confirmation after a scan; confirmed events are POSTed to the add-on API.

The add-on API is intentionally local and ingress-only. It accepts structured stage events at `/api/events`, serves records at `/record/<opaque-id>`, and retains raw transfer snapshots separately from stage events.

## Labels

Install the generator dependencies and create both PDF and PNG sheets:

```powershell
python -m pip install -r tools/requirements.txt
python tools/label_sheet.py tools/labels.example.csv --base-url http://homeassistant.local/lovelace/cultivation/record --output output/cultivation-labels
```

QR payloads contain only `base-url/<opaque-id>`. Do not put strain, recipe, dates, or other private lab data in the payload.

## Data contract

`data/schema.sql` defines Batch Master, Jar Master, Stage Events, Observations, Environmental Stage Summaries, Raw Sensor Readings, Harvest & Yield, Photos, and Interventions. Use ISO-8601 timestamps in UTC, nullable fields for unavailable measurements, and the `data_source` field for manual, QR, or sensor provenance.

Stage durations are derived from `stage_events.occurred_at`; do not enter them manually. Weekly analysis should report correlations and hypotheses with sample size, missingness, and confounders. It must propose controlled experiments only and never alter HA setpoints automatically.
