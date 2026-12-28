"""What each model may use, and which months are for learning, comparing and testing."""
import duckdb
import pandas as pd

from phx_heat.config import ROOT

DATABASE = ROOT / "data" / "phx_heat.duckdb"
TARGET = "demand_mwh"

# Phoenix time. Each period starts where the one before it ends.
VALIDATION_START = pd.Timestamp("2024-03-01")
TEST_START = pd.Timestamp("2025-03-01")
TEST_END = pd.Timestamp("2026-03-01")  # not included; suspect data starts here

DAYS_AHEAD = range(1, 8)

WEATHER = ["temp_f", "apparent_temp_f", "rh_pct", "ghi_wm2", "temp_mean_24h", "temp_max_24h"]
CALENDAR = ["hour_of_day", "day_of_week", "is_weekend", "is_holiday"]
FEATURES = {
    "24_hour": WEATHER + CALENDAR
    + ["recent_day_mwh", "lag_48h_mwh", "lag_168h_mwh", "lag_336h_mwh"],
    # Demand from 1 or 2 days earlier would not be known yet for most of the week ahead.
    "7_day": WEATHER + CALENDAR + ["lag_168h_mwh", "lag_336h_mwh"],
}

# The 24-hour prediction is made just after midnight. EIA publishes 1 to 2 hours late, so
# yesterday's demand is still missing for the last hours of the day.
FIRST_UNPUBLISHED_HOUR = 22


def add_recent_day(df: pd.DataFrame) -> pd.DataFrame:
    """Yesterday's demand at the same hour, or the day before's if not published yet."""
    published = df["hour_of_day"] < FIRST_UNPUBLISHED_HOUR
    return df.assign(recent_day_mwh=df["lag_24h_mwh"].where(published, df["lag_48h_mwh"]))


def load_table() -> pd.DataFrame:
    """The model inputs from dbt, without suspect hours or hours with no demand reading."""
    with duckdb.connect(str(DATABASE), read_only=True) as db:
        df = db.sql(f"""
            select * from fct_demand_features
            where not is_suspect and {TARGET} is not null
            order by ts_utc
        """).df()
    flags = ["is_weekend", "is_holiday"]
    df[flags] = df[flags].astype(int)
    return add_recent_day(df)


def split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Train, validation and test rows, in time order and never overlapping."""
    when = df["ts_local"]
    return (
        df[when < VALIDATION_START],
        df[(when >= VALIDATION_START) & (when < TEST_START)],
        df[(when >= TEST_START) & (when < TEST_END)],
    )


def use_weather_forecast(test: pd.DataFrame, past_forecasts: pd.DataFrame,
                         days_ahead: int) -> pd.DataFrame:
    """Swap the real weather for what was forecast days_ahead days earlier."""
    forecast = past_forecasts[past_forecasts["days_ahead"] == days_ahead].rename(columns={
        "temperature_2m_f": "temp_f",
        "apparent_temperature_f": "apparent_temp_f",
        "relative_humidity_2m_pct": "rh_pct",
        "shortwave_radiation_wm2": "ghi_wm2",
    }).set_index("ts_utc").sort_index()
    forecast["temp_mean_24h"] = forecast["temp_f"].rolling(24).mean()
    forecast["temp_max_24h"] = forecast["temp_f"].rolling(24).max()
    matched = forecast[WEATHER].reindex(test["ts_utc"])
    if matched.isna().any(axis=None):
        raise ValueError(f"The {days_ahead}-day-ahead weather forecasts have gaps")
    swapped = test.copy()
    swapped[WEATHER] = matched.to_numpy()
    return swapped
