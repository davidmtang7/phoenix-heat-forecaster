"""Hourly weather at Phoenix Sky Harbor from Open-Meteo (no key needed)."""
from datetime import date, timedelta

import pandas as pd

from phx_heat.extract.http import get_json

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
PREVIOUS_RUNS_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"

# The European, American and Canadian weather services
WEATHER_SERVICES = ["ecmwf_ifs025", "gfs_seamless", "gem_seamless"]

# Open-Meteo's name -> our column name, which includes the unit
COLUMNS = {
    "temperature_2m": "temperature_2m_f",
    "apparent_temperature": "apparent_temperature_f",
    "relative_humidity_2m": "relative_humidity_2m_pct",
    "shortwave_radiation": "shortwave_radiation_wm2",
}
COMMON_PARAMS = {
    "latitude": 33.4342,
    "longitude": -112.0116,
    "hourly": ",".join(COLUMNS),
    "temperature_unit": "fahrenheit",
    "timezone": "UTC",  # matches EIA, so hours line up
}


def _fetch(url: str, params: dict, source_api: str) -> pd.DataFrame:
    hourly = get_json(url, {**COMMON_PARAMS, **params})["hourly"]
    df = pd.DataFrame({"ts_utc": pd.to_datetime(hourly["time"])})
    for theirs, ours in COLUMNS.items():
        df[ours] = pd.Series(hourly[theirs], dtype="float64")
    df["source_api"] = source_api
    # Hours the API has no data for yet come back completely empty.
    return df.dropna(subset=list(COLUMNS.values()), how="all").reset_index(drop=True)


def fetch_weather_history(start: date, end: date) -> pd.DataFrame:
    """Past weather, requested one year at a time."""
    chunks = []
    while start <= end:
        chunk_end = min(end, start + timedelta(days=365))
        chunks.append(_fetch(
            ARCHIVE_URL,
            {"start_date": str(start), "end_date": str(chunk_end)},
            "archive",
        ))
        start = chunk_end + timedelta(days=1)
    return pd.concat(chunks, ignore_index=True)


def fetch_weather_forecast(past_days: int = 7, forecast_days: int = 8) -> pd.DataFrame:
    """The last few days plus the days ahead."""
    return _fetch(
        FORECAST_URL, {"past_days": past_days, "forecast_days": forecast_days}, "forecast"
    )


def fetch_past_forecasts(start: date, end: date, days_ahead: int) -> pd.DataFrame:
    """What was forecast for each hour, days_ahead (1 to 7) days before it happened.

    Averages several weather services, which misses by less than any one of them a week ahead.
    """
    names = {f"{theirs}_previous_day{days_ahead}": ours for theirs, ours in COLUMNS.items()}
    hourly = get_json(PREVIOUS_RUNS_URL, {
        **COMMON_PARAMS, "hourly": ",".join(names), "models": ",".join(WEATHER_SERVICES),
        "start_date": str(start), "end_date": str(end),
    })["hourly"]
    df = pd.DataFrame({"ts_utc": pd.to_datetime(hourly["time"]), "days_ahead": days_ahead})
    for theirs, ours in names.items():
        services = pd.DataFrame({m: hourly[f"{theirs}_{m}"] for m in WEATHER_SERVICES})
        df[ours] = services.astype("float64").mean(axis=1)
    return df


def fetch_current_forecast() -> pd.DataFrame:
    """The latest forecast from today on, averaged over the same services."""
    hourly = get_json(FORECAST_URL, {
        **COMMON_PARAMS, "models": ",".join(WEATHER_SERVICES), "past_days": 1, "forecast_days": 9,
    })["hourly"]
    df = pd.DataFrame({"ts_utc": pd.to_datetime(hourly["time"])})
    for theirs, ours in COLUMNS.items():
        services = pd.DataFrame({m: hourly[f"{theirs}_{m}"] for m in WEATHER_SERVICES})
        df[ours] = services.astype("float64").mean(axis=1)
    return df
