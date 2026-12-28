"""Predict SRP's hourly demand for the next 24 hours and the next 7 days, and save it.

    python -m phx_heat.ml.predict

Run the extractor and dbt first. Reported demand has looked too low since March 2026, so
past demand is replaced with SRP's own day-ahead forecasts for those same past hours.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import duckdb
import joblib
import pandas as pd

from phx_heat.config import ROOT
from phx_heat.extract.weather import fetch_current_forecast, fetch_past_forecasts
from phx_heat.io_local import overwrite_partitions
from phx_heat.ml.features import (
    DATABASE,
    DAYS_AHEAD,
    FEATURES,
    UTC_TO_PHOENIX,
    WEATHER,
    add_temp_change,
    use_weather_forecast,
)
from phx_heat.ml.train import MODELS_FOLDER

PREDICTIONS_FOLDER = ROOT / "data" / "predictions"
CORRECTION_DAYS = 45  # enough for 30 known days, even 7 days ahead


def load_history() -> tuple[pd.DataFrame, set]:
    """Past weather and SRP's forecasts by hour, and the holiday dates."""
    with duckdb.connect(str(DATABASE), read_only=True) as db:
        history = db.sql("""
            select w.ts_utc, w.temp_f, w.apparent_temp_f, w.rh_pct, w.ghi_wm2,
                   s.srp_forecast_mwh as mwh
            from stg_phx_weather as w
            left join stg_srp_day_ahead as s on s.ts_utc = w.ts_utc
            order by w.ts_utc
        """).df()
        holidays = db.sql("select holiday_date from us_holidays").df()["holiday_date"]
    history["temp_mean_24h"] = history["temp_f"].rolling(24).mean()
    return history, set(pd.to_datetime(holidays))


def build_rows(hours: pd.DatetimeIndex, history: pd.DataFrame, holidays: set) -> pd.DataFrame:
    """The same clues dbt builds, for hours that have not happened yet. No weather yet."""
    local = hours + UTC_TO_PHOENIX
    rows = pd.DataFrame({
        "ts_utc": hours, "ts_local": local, "hour_of_day": local.hour,
        "day_of_week": local.dayofweek + 1,
        "is_weekend": (local.dayofweek >= 5).astype(int),
        "is_holiday": local.normalize().isin(holidays).astype(int),
    })
    past = history.set_index("ts_utc")
    for lag in (24, 48, 168, 336):
        then = past.reindex(hours - pd.Timedelta(f"{lag}h"))
        for name in ("mwh", "temp_f", "temp_mean_24h"):
            rows[f"lag_{lag}h_{name}"] = then[name].to_numpy()
    return rows


def start_from_newest_known(rows: pd.DataFrame, forecast: str) -> pd.DataFrame:
    """Yesterday (or last week), or one step further back where that reading is missing."""
    usual, fallback = ("24h", "48h") if forecast == "24_hour" else ("168h", "336h")
    missing = rows[f"lag_{usual}_mwh"].isna()
    rows = rows.assign(**{
        f"start_{name}": rows[f"lag_{usual}_{name}"].mask(missing, rows[f"lag_{fallback}_{name}"])
        for name in ("mwh", "temp_f", "temp_mean_24h")
    })
    if rows["start_mwh"].isna().any():
        raise ValueError(f"No recent demand to start the {forecast} forecast from")
    return rows


def predict(now: datetime, history: pd.DataFrame, holidays: set, past_forecasts: pd.DataFrame,
            current: pd.DataFrame, models: dict) -> pd.DataFrame:
    """One row per forecast and hour, starting with the first full hour after now."""
    if pd.Timestamp(now) - history["ts_utc"].max() > pd.Timedelta("3h"):
        raise ValueError("The data is out of date. Run the extractor and dbt build first.")
    first = pd.Timestamp(now).floor("h") + pd.Timedelta("1h")
    results = []
    for forecast, days in {"24_hour": [1], "7_day": list(DAYS_AHEAD)}.items():
        hours = pd.date_range(first, periods=24 * len(days), freq="h")
        rows = start_from_newest_known(build_rows(hours, history, holidays), forecast)
        rows["days_ahead"] = [d for d in days for _ in range(24)]
        for day, part in rows.groupby("days_ahead"):
            # Older forecasts teach the correction. The current one covers the hours ahead.
            older = past_forecasts[(past_forecasts["days_ahead"] == day)
                                   & (past_forecasts["ts_utc"] < current["ts_utc"].min())]
            weather = pd.concat([older, current.assign(days_ahead=day)], ignore_index=True)
            ready = add_temp_change(use_weather_forecast(
                part.assign(**dict.fromkeys(WEATHER, float("nan"))), weather, history, day))
            results.append(ready.assign(
                forecast=forecast, predicted_mwh=models[forecast].predict(ready).round(1)))
    columns = ["forecast", "ts_utc", "ts_local", "days_ahead", "predicted_mwh", "temp_f",
               "start_mwh"]
    return pd.concat(results, ignore_index=True)[columns]


def main() -> None:
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    history, holidays = load_history()
    start, end = now.date() - timedelta(days=CORRECTION_DAYS), now.date()
    with ThreadPoolExecutor(max_workers=3) as pool:
        past = pool.map(lambda day: fetch_past_forecasts(start, end, day), DAYS_AHEAD)
        past_forecasts = pd.concat(past, ignore_index=True)
    models = {f: joblib.load(MODELS_FOLDER / f"{f}_live.joblib") for f in FEATURES}
    predictions = predict(now, history, holidays, past_forecasts, fetch_current_forecast(), models)

    predictions["run_ts_utc"] = pd.Timestamp(now)
    predictions["start_source"] = "srp_day_ahead_forecast"
    # One folder per Phoenix day. Running again the same day replaces that day's file.
    predictions["run_dt"] = str((pd.Timestamp(now) + UTC_TO_PHOENIX).date())
    overwrite_partitions(predictions, PREDICTIONS_FOLDER, "run_dt")

    week = predictions[predictions["forecast"] == "7_day"]
    daily = week.groupby(week["ts_local"].dt.date).agg(
        hours=("predicted_mwh", "size"), peak_mwh=("predicted_mwh", "max"),
        high_f=("temp_f", "max"))
    print(daily.round({"peak_mwh": 0, "high_f": 1}).to_string())


if __name__ == "__main__":
    main()
