-- Past hourly weather at Sky Harbor. An hour can appear once per source_api.
CREATE EXTERNAL TABLE IF NOT EXISTS phx_heat_raw.raw_openmeteo_hourly (
  ts_utc                    timestamp,
  temperature_2m_f          double,
  apparent_temperature_f    double,
  relative_humidity_2m_pct  double,
  shortwave_radiation_wm2   double,
  source_api                string,
  ingested_at               timestamp
)
PARTITIONED BY (dt string)
STORED AS PARQUET
LOCATION 's3://<BUCKET>/raw/openmeteo_hourly/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled'='true',
  'projection.dt.type'='date',
  'projection.dt.format'='yyyy-MM-dd',
  'projection.dt.range'='2019-01-01,NOW',
  'projection.dt.interval'='1',
  'projection.dt.interval.unit'='DAYS',
  'storage.location.template'='s3://<BUCKET>/raw/openmeteo_hourly/dt=${dt}/'
);
