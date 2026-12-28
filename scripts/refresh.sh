#!/usr/bin/env bash
# Update the forecast using the data folder: add new days, clean, predict, write dashboard files.
# Needs EIA_API_KEY, past data in data/raw and the live models in data/models.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== Download new data"
python -m phx_heat.extract.run --local --catch-up

echo "== Clean and test"
(cd dbt && dbt build)

echo "== Predict"
python -W ignore::DeprecationWarning -m phx_heat.ml.predict
python -m phx_heat.export
