"""Download demand and weather, and save them as raw Parquet files.

Daily run (re-downloads the last few days, because EIA revises them):
    python -m phx_heat.extract.run --local     (save on this computer)
    python -m phx_heat.extract.run --s3        (save to the S3 bucket)
The same, but reaching back far enough to fill any days that were missed:
    python -m phx_heat.extract.run --local --catch-up
Backfill a date range:
    python -m phx_heat.extract.run --local --start 2023-01-01 --end 2026-12-22
"""
import argparse
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import boto3
import pandas as pd

from phx_heat import io_local, io_s3
from phx_heat.config import ROOT, load_settings
from phx_heat.extract.eia import fetch_srp_demand
from phx_heat.extract.weather import fetch_weather_forecast, fetch_weather_history

log = logging.getLogger("phx_heat.extract")

LOCAL_RAW = ROOT / "data" / "raw"
EIA_LOOKBACK_DAYS = 7
WEATHER_LOOKBACK_DAYS = 14
FORECAST_PAST_DAYS = 7


def combine_weather(history: pd.DataFrame, forecast: pd.DataFrame, start: date,
                    now: datetime) -> pd.DataFrame:
    """Past weather from both APIs. An hour may appear once per source; dbt picks one.

    Both APIs also return hours that haven't happened yet. Those are predictions,
    so they must not be saved as if they were observed.
    """
    both = pd.concat([history, forecast], ignore_index=True)
    past = both["ts_utc"].between(pd.Timestamp(start), pd.Timestamp(now))
    return both[past].reset_index(drop=True)


def run(start: date | None, end: date | None, now: datetime) -> dict[str, pd.DataFrame]:
    """Fetch everything first, so a failed download never leaves a partial save."""
    today = now.date()
    end = end or today
    eia_start = start or today - timedelta(days=EIA_LOOKBACK_DAYS)
    weather_start = start or today - timedelta(days=WEATHER_LOOKBACK_DAYS)

    demand = fetch_srp_demand(eia_start, end, load_settings().eia_api_key)
    history = fetch_weather_history(weather_start, end)
    forecast = fetch_weather_forecast(past_days=FORECAST_PAST_DAYS)

    # Whole days only: a day's folder is replaced, so it must hold every row we have.
    in_range = forecast["ts_utc"] < pd.Timestamp(end + timedelta(days=1))
    weather = combine_weather(history, forecast[in_range], weather_start, now)

    demand["dt"] = demand["period_utc"].dt.strftime("%Y-%m-%d")
    weather["dt"] = weather["ts_utc"].dt.strftime("%Y-%m-%d")
    forecast["run_ts_utc"] = pd.Timestamp(now)
    forecast["run_dt"] = str(today)

    tables = {
        "eia_srp_demand": demand,
        "openmeteo_hourly": weather,
        "openmeteo_forecast": forecast,
    }
    for df in tables.values():
        df["ingested_at"] = pd.Timestamp(now)
    return tables


def catch_up_start(folder: Path, today: date) -> date | None:
    """Where to start so no day is missed, or None if the normal lookback is enough."""
    days = [p.name.removeprefix("dt=") for p in folder.glob("dt=*")]
    if not days:
        raise RuntimeError(f"No saved data in {folder}, so there is nothing to catch up from")
    newest = date.fromisoformat(max(days))
    # The newest saved days may be incomplete, so download those again too.
    start = newest - timedelta(days=EIA_LOOKBACK_DAYS)
    return start if newest < today - timedelta(days=EIA_LOOKBACK_DAYS - 1) else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", type=date.fromisoformat, help="first day, YYYY-MM-DD (UTC)")
    parser.add_argument("--end", type=date.fromisoformat, help="last day, YYYY-MM-DD (UTC)")
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--local", action="store_true", help="save to data/raw/")
    where.add_argument("--s3", action="store_true", help="save to raw/ in the S3 bucket")
    parser.add_argument("--catch-up", action="store_true",
                        help="with --local: also fill any days missed since the last run")
    args = parser.parse_args()
    if args.catch_up and (args.s3 or args.start):
        parser.error("--catch-up only works with --local, and without --start")
    if args.end and not args.start:
        parser.error("--end needs --start")
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    if args.start and args.start > (args.end or now.date()):
        parser.error("--start is after --end")
    if args.catch_up:
        args.start = catch_up_start(LOCAL_RAW / "eia_srp_demand", now.date())
    settings = load_settings()
    if args.s3 and not settings.s3_bucket:
        parser.error("S3_BUCKET is missing. Add it to .env (see .env.example).")

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for name, df in run(args.start, args.end, now).items():
        key = "run_dt" if name == "openmeteo_forecast" else "dt"
        if args.s3:
            s3 = boto3.client("s3", region_name=settings.aws_region)
            days = io_s3.overwrite_partitions(df, s3, settings.s3_bucket, f"raw/{name}", key)
        else:
            days = io_local.overwrite_partitions(df, LOCAL_RAW / name, key)
        log.info("%s: %s rows in %s folder(s)", name, f"{len(df):,}", days)


if __name__ == "__main__":
    main()
