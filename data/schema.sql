-- AI-ready cultivation records. Nullable measurements mean "not available".
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS batch_master (
  batch_id TEXT PRIMARY KEY,
  parent_batch_id TEXT,
  strain TEXT NOT NULL,
  culture_generation INTEGER,
  culture_source TEXT,
  recipe_version TEXT,
  rice_quantity_g REAL,
  broth_quantity_ml REAL,
  water_source TEXT,
  sterilization_profile TEXT,
  inoculation_method TEXT,
  autoclave_id TEXT,
  autoclave_temperature_c REAL,
  autoclave_pressure_kpa REAL,
  autoclave_duration_min REAL,
  autoclave_cycle_result TEXT,
  autoclave_deviation TEXT,
  autoclave_timestamp TEXT NOT NULL,
  operator TEXT NOT NULL,
  equipment_id TEXT,
  status TEXT NOT NULL CHECK (status IN ('active','harvested','discarded','contaminated','closed')),
  notes TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingredient_lots (
  ingredient_lot_id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  ingredient_name TEXT NOT NULL,
  lot_number TEXT,
  quantity REAL,
  unit TEXT,
  recorded_at TEXT NOT NULL,
  operator TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jar_master (
  jar_id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  jar_type TEXT,
  lid_filter_type TEXT,
  fill_weight_g REAL,
  current_stage TEXT NOT NULL,
  current_location TEXT,
  shelf_position TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stage_events (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  jar_id TEXT REFERENCES jar_master(jar_id),
  stage TEXT NOT NULL CHECK (stage IN ('autoclaved','inoculated','dark_incubation','transferred_to_light','primordia','primordia_observed','fruiting','harvested','dried','packaged','discarded','contaminated')),
  occurred_at TEXT NOT NULL,
  operator TEXT NOT NULL,
  source_location TEXT,
  destination_location TEXT,
  reason TEXT,
  colonization_pct REAL CHECK (colonization_pct IS NULL OR colonization_pct BETWEEN 0 AND 100),
  condensation_level TEXT,
  notes TEXT,
  data_source TEXT NOT NULL CHECK (data_source IN ('manual_entry','qr_scan','sensor')),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS observations (
  observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  jar_id TEXT REFERENCES jar_master(jar_id),
  observed_at TEXT NOT NULL,
  operator TEXT NOT NULL,
  data_source TEXT NOT NULL CHECK (data_source IN ('manual_entry','qr_scan','sensor')),
  colonization_pct REAL CHECK (colonization_pct IS NULL OR colonization_pct BETWEEN 0 AND 100),
  mycelial_density TEXT,
  mycelial_color TEXT,
  condensation_level TEXT,
  substrate_dryness TEXT,
  contamination_status TEXT,
  contamination_type TEXT,
  primordia_count INTEGER,
  fruiting_body_count INTEGER,
  average_height_mm REAL,
  morphology_score REAL,
  photo_id TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS environmental_stage_summaries (
  summary_id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  jar_id TEXT REFERENCES jar_master(jar_id),
  stage TEXT NOT NULL,
  stage_start TEXT NOT NULL,
  stage_end TEXT,
  temperature_min_c REAL, temperature_max_c REAL, temperature_avg_c REAL, temperature_sd_c REAL,
  rh_min_pct REAL, rh_max_pct REAL, rh_avg_pct REAL, rh_sd_pct REAL,
  co2_min_ppm REAL, co2_max_ppm REAL, co2_avg_ppm REAL, co2_sd_ppm REAL,
  light_min_lux REAL, light_max_lux REAL, light_avg_lux REAL, light_sd_lux REAL,
  vpd_min_kpa REAL, vpd_max_kpa REAL, vpd_avg_kpa REAL, vpd_sd_kpa REAL,
  airflow_min REAL, airflow_max REAL, airflow_avg REAL, airflow_sd REAL,
  missing_fields TEXT,
  equipment_id TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw_sensor_readings (
  reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
  equipment_id TEXT NOT NULL,
  sensor_entity TEXT NOT NULL,
  recorded_at TEXT NOT NULL,
  temperature_c REAL, rh_pct REAL, co2_ppm REAL, light_lux REAL, vpd_kpa REAL, airflow REAL,
  light_state TEXT, photoperiod TEXT, door_state TEXT, fan_state TEXT, humidifier_state TEXT, exhaust_state TEXT,
  raw_value TEXT,
  batch_id TEXT,
  jar_id TEXT,
  data_source TEXT NOT NULL DEFAULT 'sensor'
);

CREATE TABLE IF NOT EXISTS harvest_yield (
  harvest_id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  jar_id TEXT REFERENCES jar_master(jar_id),
  harvested_at TEXT NOT NULL,
  operator TEXT NOT NULL,
  fresh_weight_g REAL,
  dry_weight_g REAL,
  biological_efficiency_pct REAL,
  usable_jars INTEGER,
  rejected_jars INTEGER,
  contamination_loss_g REAL,
  grade TEXT,
  drying_method TEXT,
  drying_started_at TEXT,
  drying_completed_at TEXT,
  drying_temperature_c REAL,
  packaging_date TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS photos (
  photo_id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  jar_id TEXT REFERENCES jar_master(jar_id),
  captured_at TEXT NOT NULL,
  operator TEXT NOT NULL,
  storage_url TEXT NOT NULL,
  stage TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS interventions (
  intervention_id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  jar_id TEXT REFERENCES jar_master(jar_id),
  occurred_at TEXT NOT NULL,
  operator TEXT NOT NULL,
  intervention_type TEXT NOT NULL,
  equipment_id TEXT,
  before_state TEXT,
  after_state TEXT,
  corrective_action TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS cost_records (
  cost_id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  recorded_at TEXT NOT NULL,
  operator TEXT NOT NULL,
  category TEXT NOT NULL CHECK (category IN ('ingredient','consumable','electricity','labor','waste','sales')),
  description TEXT,
  quantity REAL,
  unit TEXT,
  amount REAL,
  currency TEXT,
  grade TEXT,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS learning_reports (
  report_id INTEGER PRIMARY KEY AUTOINCREMENT,
  period_start TEXT NOT NULL,
  period_end TEXT NOT NULL,
  generated_at TEXT NOT NULL,
  sample_size INTEGER NOT NULL,
  missing_data_summary TEXT,
  confounders TEXT,
  correlations TEXT,
  hypotheses TEXT,
  proposed_experiments TEXT,
  approval_status TEXT NOT NULL DEFAULT 'pending' CHECK (approval_status IN ('pending','approved','rejected'))
);

CREATE TABLE IF NOT EXISTS experiment_plans (
  experiment_id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_id INTEGER REFERENCES learning_reports(report_id),
  name TEXT NOT NULL,
  control_batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  treatment_batch_id TEXT NOT NULL REFERENCES batch_master(batch_id),
  single_changed_variable TEXT NOT NULL,
  success_metrics TEXT NOT NULL,
  approval_status TEXT NOT NULL DEFAULT 'pending' CHECK (approval_status IN ('pending','approved','rejected','completed')),
  approved_by TEXT,
  approved_at TEXT
);

CREATE VIEW IF NOT EXISTS stage_durations AS
SELECT
  batch_id,
  MIN(CASE WHEN stage = 'autoclaved' THEN occurred_at END) AS autoclaved_at,
  MIN(CASE WHEN stage = 'inoculated' THEN occurred_at END) AS inoculated_at,
  MIN(CASE WHEN stage = 'transferred_to_light' THEN occurred_at END) AS transferred_to_light_at,
  MIN(CASE WHEN stage IN ('primordia', 'primordia_observed') THEN occurred_at END) AS primordia_at,
  MIN(CASE WHEN stage = 'harvested' THEN occurred_at END) AS harvested_at,
  ROUND((julianday(MIN(CASE WHEN stage = 'inoculated' THEN occurred_at END)) - julianday(MIN(CASE WHEN stage = 'autoclaved' THEN occurred_at END))) * 24, 2) AS autoclave_to_inoculation_hours,
  ROUND((julianday(MIN(CASE WHEN stage = 'transferred_to_light' THEN occurred_at END)) - julianday(MIN(CASE WHEN stage = 'inoculated' THEN occurred_at END))) * 24, 2) AS inoculation_to_transfer_hours,
  ROUND((julianday(MIN(CASE WHEN stage = 'primordia' THEN occurred_at END)) - julianday(MIN(CASE WHEN stage = 'transferred_to_light' THEN occurred_at END))) * 24, 2) AS transfer_to_primordia_hours,
  ROUND((julianday(MIN(CASE WHEN stage = 'harvested' THEN occurred_at END)) - julianday(MIN(CASE WHEN stage IN ('primordia', 'primordia_observed') THEN occurred_at END))) * 24, 2) AS primordia_to_harvest_hours,
  ROUND((julianday(MIN(CASE WHEN stage = 'harvested' THEN occurred_at END)) - julianday(MIN(CASE WHEN stage = 'autoclaved' THEN occurred_at END))) * 24, 2) AS total_cycle_hours
FROM stage_events
GROUP BY batch_id;

CREATE VIEW IF NOT EXISTS yield_trend AS
SELECT harvested_at, batch_id, dry_weight_g, biological_efficiency_pct, grade
FROM harvest_yield
ORDER BY harvested_at;

CREATE VIEW IF NOT EXISTS contamination_rate_trend AS
SELECT date(occurred_at) AS period, COUNT(DISTINCT batch_id) AS contaminated_batches,
  ROUND(100.0 * COUNT(DISTINCT batch_id) / NULLIF((SELECT COUNT(*) FROM batch_master WHERE date(created_at) <= date(stage_events.occurred_at)), 0), 2) AS contamination_rate_pct
FROM stage_events
WHERE stage = 'contaminated'
GROUP BY date(occurred_at)
ORDER BY period;

CREATE VIEW IF NOT EXISTS batch_comparison AS
SELECT b.batch_id, b.strain, b.recipe_version,
  (SELECT e.destination_location FROM stage_events e WHERE e.batch_id = b.batch_id AND e.destination_location IS NOT NULL ORDER BY e.occurred_at DESC LIMIT 1) AS chamber,
  d.inoculation_to_transfer_hours, d.transfer_to_primordia_hours, d.primordia_to_harvest_hours, d.total_cycle_hours,
  h.dry_weight_g, h.biological_efficiency_pct,
  c.completeness_pct
FROM batch_master b
LEFT JOIN stage_durations d ON d.batch_id = b.batch_id
LEFT JOIN harvest_yield h ON h.batch_id = b.batch_id AND h.jar_id IS NULL
LEFT JOIN batch_data_completeness c ON c.batch_id = b.batch_id;

CREATE VIEW IF NOT EXISTS transfer_queue AS
SELECT batch_id, MAX(occurred_at) AS dark_started_at,
  ROUND((julianday('now') - julianday(MAX(occurred_at))) * 24, 2) AS incubation_age_hours
FROM stage_events
WHERE stage = 'dark_incubation'
  AND NOT EXISTS (SELECT 1 FROM stage_events later WHERE later.batch_id = stage_events.batch_id AND later.stage = 'transferred_to_light' AND later.occurred_at > stage_events.occurred_at)
GROUP BY batch_id;

CREATE VIEW IF NOT EXISTS batch_data_completeness AS
SELECT b.batch_id,
  ROUND(100.0 * (
    (CASE WHEN EXISTS (SELECT 1 FROM stage_events e WHERE e.batch_id = b.batch_id AND e.stage = 'inoculated') THEN 1 ELSE 0 END) +
    (CASE WHEN EXISTS (SELECT 1 FROM stage_events e WHERE e.batch_id = b.batch_id AND e.stage = 'transferred_to_light') THEN 1 ELSE 0 END) +
    (CASE WHEN EXISTS (SELECT 1 FROM observations o WHERE o.batch_id = b.batch_id) THEN 1 ELSE 0 END) +
    (CASE WHEN EXISTS (SELECT 1 FROM environmental_stage_summaries s WHERE s.batch_id = b.batch_id) THEN 1 ELSE 0 END) +
    (CASE WHEN EXISTS (SELECT 1 FROM harvest_yield h WHERE h.batch_id = b.batch_id) THEN 1 ELSE 0 END)
  ) / 5.0, 0) AS completeness_pct
FROM batch_master b;

CREATE INDEX IF NOT EXISTS idx_stage_events_batch_time ON stage_events(batch_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_observations_batch_time ON observations(batch_id, observed_at);
CREATE INDEX IF NOT EXISTS idx_raw_sensor_batch_time ON raw_sensor_readings(batch_id, recorded_at);
