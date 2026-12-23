"""Save tables as Parquet in S3, one folder per day, laid out like the local files."""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from phx_heat.io_local import to_parquet_bytes


def overwrite_partitions(df: pd.DataFrame, s3, bucket: str, prefix: str,
                         partition_col: str) -> int:
    """Replace the file for each day present in df. Other days are left alone.

    Every day has one file with a fixed name, so saving it again replaces the old
    one. S3 swaps in the new file only when the whole upload has arrived.
    """
    def upload(day_and_rows) -> None:
        day, rows = day_and_rows
        s3.put_object(
            Bucket=bucket,
            Key=f"{prefix}/{partition_col}={day}/data.parquet",
            Body=to_parquet_bytes(rows.drop(columns=partition_col)),
        )

    # Several uploads at once, because a backfill is thousands of small files.
    with ThreadPoolExecutor(max_workers=8) as pool:
        return len(list(pool.map(upload, df.groupby(partition_col))))
