"""Pull SRP hourly demand (EIA) and Phoenix hourly temperature (Open-Meteo) to data/.

Usage: python src/extract.py [--start 2023-01-01] [--end 2026-12-15]
All timestamps are saved in UTC so the two sources join directly.
"""
import argparse
import os
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"

EIA_URL = "https://api.eia.gov/v2/electricity/rto/region-data/data/"
WEATHER_URL = "https://archive-api.open-meteo.com/v1/archive"
PAGE_SIZE = 5000  # EIA's maximum rows per request
PHOENIX = {"latitude": 33.4484, "longitude": -112.0740}


def get_json(url, params):
    response = requests.get(url, params=params, timeout=120)
    if not response.ok:
        # Don't use raise_for_status(): its message includes the URL, and so the API key.
        raise RuntimeError(f"{url} returned HTTP {response.status_code}")
    return response.json()


def fetch_demand(start, end, api_key):
    """SRP hourly demand in MWh, one row per UTC hour."""
    rows = []
    while True:
        page = get_json(EIA_URL, {
            "api_key": api_key,
            "frequency": "hourly",
            "data[0]": "value",
            "facets[respondent][]": "SRP",
            "facets[type][]": "D",  # D = actual demand
            "start": f"{start}T00",
            "end": f"{end}T23",
            "sort[0][column]": "period",
            "sort[0][direction]": "asc",
            "offset": len(rows),
            "length": PAGE_SIZE,
        })["response"]
        rows += page["data"]
        if not page["data"] or len(rows) >= int(page["total"]):
            break

    df = pd.DataFrame(rows)
    return pd.DataFrame({
        "time_utc": pd.to_datetime(df["period"], format="%Y-%m-%dT%H", utc=True),
        "demand_mwh": pd.to_numeric(df["value"]),  # EIA sends numbers as strings
    })


def fetch_temperature(start, end):
    """Phoenix hourly air temperature in °F, one row per UTC hour."""
    hourly = get_json(WEATHER_URL, {
        **PHOENIX,
        "start_date": start,
        "end_date": end,
        "hourly": "temperature_2m",
        "temperature_unit": "fahrenheit",
        "timezone": "GMT",
    })["hourly"]
    return pd.DataFrame({
        "time_utc": pd.to_datetime(hourly["time"], utc=True),
        "temp_f": hourly["temperature_2m"],
    })


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2023-01-01")
    # The weather archive runs several days behind, so stop a week short of today.
    parser.add_argument("--end", default=str(date.today() - timedelta(days=7)))
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    api_key = os.getenv("EIA_API_KEY")
    if not api_key:
        raise SystemExit("EIA_API_KEY is missing from .env")

    DATA_DIR.mkdir(exist_ok=True)
    for name, df in {
        "srp_demand": fetch_demand(args.start, args.end, api_key),
        "phoenix_temperature": fetch_temperature(args.start, args.end),
    }.items():
        path = DATA_DIR / f"{name}.csv"
        df.to_csv(path, index=False)
        print(f"{path.name}: {len(df):,} rows, {df.time_utc.min()} to {df.time_utc.max()}")


if __name__ == "__main__":
    main()
