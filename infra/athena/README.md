# Athena setup

Run these in the Athena query editor, in order and one file at a time, using the
`phx_heat` workgroup. Replace `<BUCKET>` with the name of the S3 bucket.

The tables only describe the files in `raw/`; no data is copied. Each table lists its
folder pattern (`dt=YYYY-MM-DD`), so Athena finds new days without a crawler.

Workgroup `phx_heat`: results go to `s3://<BUCKET>/athena-results/`, client settings are
overridden, and a query is stopped if it scans more than 1 GB.
