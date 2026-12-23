-- Weather forecasts, one folder per day the extractor ran.
CREATE EXTERNAL TABLE IF NOT EXISTS phx_heat_raw.raw_openmeteo_forecast (
  ts_utc                    timestamp,
  temperature_2m_f          double,
  apparent_temperature_f    double,
  relative_humidity_2m_pct  double,
  shortwave_radiation_wm2   double,
  source_api                string,
  run_ts_utc                timestamp,
  ingested_at               timestamp
)
PARTITIONED BY (run_dt string)
STORED AS PARQUET
LOCATION 's3://<BUCKET>/raw/openmeteo_forecast/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled'='true',
  'projection.run_dt.type'='date',
  'projection.run_dt.format'='yyyy-MM-dd',
  'projection.run_dt.range'='2026-12-01,NOW',
  'projection.run_dt.interval'='1',
  'projection.run_dt.interval.unit'='DAYS',
  'storage.location.template'='s3://<BUCKET>/raw/openmeteo_forecast/run_dt=${run_dt}/'
);
