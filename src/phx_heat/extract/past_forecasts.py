"""Download old weather forecasts for the test months, to score the model realistically.

    python -m phx_heat.extract.past_forecasts
"""
from datetime import timedelta

import pandas as pd

from phx_heat.config import ROOT
from phx_heat.extract.weather import fetch_past_forecasts
from phx_heat.ml.features import DAYS_AHEAD, TEST_END, TEST_START

PATH = ROOT / "data" / "raw" / "openmeteo_past_forecasts" / "data.parquet"


def main() -> None:
    # Extra days before the test, because the correction learns from the 30 days before.
    start, end = TEST_START.date() - timedelta(days=45), TEST_END.date() + timedelta(days=1)
    df = pd.concat([fetch_past_forecasts(start, end, d) for d in DAYS_AHEAD], ignore_index=True)
    PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(PATH, index=False)
    print(f"{len(df):,} rows saved, {df.isna().any(axis=1).sum():,} with a blank")


if __name__ == "__main__":
    main()
