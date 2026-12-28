# Athena setup

Run these in the Athena query editor, in order and one file at a time, using the
`phx_heat` workgroup. Replace `<BUCKET>` with the name of the S3 bucket.

The tables only describe the files in `raw/`; no data is copied. Each table lists its
folder pattern (`dt=YYYY-MM-DD`), so Athena finds new days without a crawler.

Workgroup `phx_heat`: results go to `s3://<BUCKET>/athena-results/`, client settings are
overridden, and a query is stopped if it scans more than 1 GB.

## Switching dbt from DuckDB to Athena

**Status: not run yet.** AWS denies this account access to the Glue Data Catalog, where
Athena keeps its list of tables. dbt runs on DuckDB until that is fixed.

1. Check that access works: `aws glue get-databases` should no longer be denied.
2. Create the `phx_heat` workgroup described above, then run the four SQL files.
3. Create the database dbt writes to: `CREATE DATABASE IF NOT EXISTS phx_heat;`
4. Copy the newest data to S3: `python -m phx_heat.extract.run --s3`, with `--start` set to
   the last day already there.
5. Install the adapter: `pip install -e ".[athena]"`
6. Load the bucket name, then run dbt on Athena. The unit tests use DuckDB-only SQL, so
   they are left out:

   ```bash
   set -a; source .env; set +a
   cd dbt && dbt build --target athena --exclude-resource-type unit_test
   ```
7. Compare row counts and values with the DuckDB tables before relying on it. Athena's
   median is approximate, so check that the same readings are marked as drops.

The forecast code still reads the DuckDB file, so it would need to read from Athena too.
