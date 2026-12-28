#!/usr/bin/env bash
# The daily run: get past data from S3, add new days, clean, predict, save back to S3.
# Needs S3_BUCKET, EIA_API_KEY and AWS access. Nothing is saved to S3 unless every step works.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${S3_BUCKET:?is missing}"

echo "== Get past data and models"
aws s3 sync "s3://$S3_BUCKET/raw" data/raw --only-show-errors \
  --exclude "*" --include "eia_srp_demand/*" --include "openmeteo_hourly/*"
aws s3 sync "s3://$S3_BUCKET/models" data/models --only-show-errors

echo "== Download new data"
python -m phx_heat.extract.run --local --catch-up

echo "== Clean and test"
(cd dbt && dbt build)

echo "== Predict"
python -W ignore::DeprecationWarning -m phx_heat.ml.predict
python -m phx_heat.export

echo "== Save to S3"
aws s3 sync data/raw "s3://$S3_BUCKET/raw" --only-show-errors \
  --exclude "*" --include "*/*dt=*/data.parquet"
aws s3 sync data/predictions "s3://$S3_BUCKET/predictions" --only-show-errors \
  --exclude "*" --include "run_dt=*/data.parquet"
aws s3 sync data/app "s3://$S3_BUCKET/app" --only-show-errors --exclude "*" --include "*.parquet"
echo "Done"
