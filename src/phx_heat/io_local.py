"""Save tables as Parquet, one folder per day, on the local disk."""
import os
from pathlib import Path

import pandas as pd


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
        rows.drop(columns=partition_col).to_parquet(
            temporary, index=False, compression="snappy", coerce_timestamps="ms"
        )
        os.replace(temporary, target / "data.parquet")
        days += 1
    return days
