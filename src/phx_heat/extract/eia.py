"""SRP hourly demand, and SRP's own day-ahead demand forecast, from EIA."""
import time
from datetime import date

import pandas as pd

from phx_heat.extract.http import get_json

URL = "https://api.eia.gov/v2/electricity/rto/region-data/data/"
PAGE_SIZE = 5000  # the most rows EIA sends per request
SERIES = ["D", "DF"]  # D = actual demand, DF = SRP's day-ahead forecast


def fetch_srp_demand(start: date, end: date, api_key: str) -> pd.DataFrame:
    """One row per UTC hour and series, for every hour from start to end inclusive.

    Values are kept exactly as EIA sends them, including blanks and impossible spikes.
    Cleaning happens later, in dbt, so the original is never lost.
    """
    rows: list[dict] = []
    while True:
        page = get_json(URL, {
            "api_key": api_key,
            "frequency": "hourly",
            "data[0]": "value",
            "facets[respondent][]": "SRP",
            "facets[type][]": SERIES,
            "start": f"{start}T00",
            "end": f"{end}T23",
            # Sort by both columns, so rows can't move between pages.
            "sort[0][column]": "period",
            "sort[0][direction]": "asc",
            "sort[1][column]": "type",
            "sort[1][direction]": "asc",
            "offset": len(rows),
            "length": PAGE_SIZE,
        })["response"]
        rows += page["data"]
        total = int(page["total"])
        if len(rows) >= total or not page["data"]:
            break
        time.sleep(1)  # be polite to a free public API

    if not rows:
        raise RuntimeError(f"EIA returned no SRP data for {start} to {end}")
    if len(rows) != total:
        raise RuntimeError(f"EIA said {total} rows but sent {len(rows)}")

    raw = pd.DataFrame(rows)
    df = pd.DataFrame({
        "period_utc": pd.to_datetime(raw["period"], format="%Y-%m-%dT%H"),
        "respondent": raw["respondent"],
        "type": raw["type"],
        "value_mwh": pd.to_numeric(raw["value"]).astype("float64"),  # sent as text
        "value_units": raw["value-units"],
    })
    if df.duplicated(["period_utc", "type"]).any():
        raise RuntimeError("EIA sent the same hour twice")
    return df
