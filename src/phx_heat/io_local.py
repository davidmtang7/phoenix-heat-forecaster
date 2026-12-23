"""Save tables as Parquet, one folder per day, on the local disk."""
import os
from io import BytesIO
from pathlib import Path

import pandas as pd


def to_parquet_bytes(df: pd.DataFrame) -> bytes:
    """The one place that sets the file format, so local and S3 files are the same."""
    buffer = BytesIO()
    df.to_parquet(buffer, index=False, compression="snappy", coerce_timestamps="ms")
    return buffer.getvalue()


def overwrite_partitions(df: pd.DataFrame, folder: Path, partition_col: str) -> int:
    """Replace the folder for each day present in df. Other days are left alone.

    Replacing instead of adding is what makes a second run safe: no duplicates.
    """
    days = 0
    for day, rows in df.groupby(partition_col):
        target = folder / f"{partition_col}={day}"
        target.mkdir(parents=True, exist_ok=True)
        # Write to a temporary name first, so a crash can't leave a half-written file.
        temporary = target / "data.parquet.tmp"
        temporary.write_bytes(to_parquet_bytes(rows.drop(columns=partition_col)))
        os.replace(temporary, target / "data.parquet")
        days += 1
    return days
