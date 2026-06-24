CREATE TABLE IF NOT EXISTS "manufacturing_6g_dataset" (
  "timestamp" TIMESTAMP,
  "machine_id" SMALLINT,
  "operation_mode" VARCHAR,
  "temperature_c" DECIMAL,
  "vibration_hz" DECIMAL,
  "power_consumption_kw" DECIMAL,
  "network_latency_ms" DECIMAL,
  "packet_loss_%" DECIMAL,
  "quality_control_defect_rate_%" DECIMAL,
  "production_speed_units_per_hr" DECIMAL,
  "predictive_maintenance_score" DECIMAL,
  "error_rate_%" DECIMAL,
  "efficiency_status" VARCHAR
);