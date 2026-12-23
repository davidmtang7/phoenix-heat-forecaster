-- Hourly SRP demand (type D) and SRP's day-ahead forecast (type DF), as EIA reports them.
-- Blanks and impossible spikes are kept here and cleaned later in dbt.
CREATE EXTERNAL TABLE IF NOT EXISTS phx_heat_raw.raw_eia_srp_demand (
  period_utc   timestamp,
  respondent   string,
  type         string,
  value_mwh    double,
  value_units  string,
  ingested_at  timestamp
)
PARTITIONED BY (dt string)
STORED AS PARQUET
LOCATION 's3://<BUCKET>/raw/eia_srp_demand/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled'='true',
  'projection.dt.type'='date',
  'projection.dt.format'='yyyy-MM-dd',
  'projection.dt.range'='2019-01-01,NOW',
  'projection.dt.interval'='1',
  'projection.dt.interval.unit'='DAYS',
  'storage.location.template'='s3://<BUCKET>/raw/eia_srp_demand/dt=${dt}/'
);
