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
UTC_TO_PHOENIX = pd.Timedelta("-7h")

WEATHER = ["temp_f", "apparent_temp_f", "rh_pct", "ghi_wm2", "temp_mean_24h", "temp_max_24h"]
CALENDAR = ["hour_of_day", "day_of_week", "is_weekend", "is_holiday"]
FEATURES = {
    "24_hour": WEATHER + CALENDAR
    + ["recent_day_mwh", "lag_48h_mwh", "lag_168h_mwh", "lag_336h_mwh"],
    # Demand from 1 or 2 days earlier would not be known yet for most of the week ahead.
    "7_day": WEATHER + CALENDAR + ["lag_168h_mwh", "lag_336h_mwh"],
}

# Demand has grown since 2019, so the models predict the change from a recent reading
# (such as "300 more than last week") instead of the full amount.
STARTING_POINT = {"24_hour": "recent_day_mwh", "7_day": "lag_168h_mwh"}

# The 24-hour prediction is made just after midnight. EIA publishes 1 to 2 hours late, so
# yesterday's demand is still missing for the last hours of the day.
FIRST_UNPUBLISHED_HOUR = 22


def add_recent_day(df: pd.DataFrame) -> pd.DataFrame:
    """Yesterday's demand at the same hour, or the day before's if not published yet."""
    published = df["hour_of_day"] < FIRST_UNPUBLISHED_HOUR
    return df.assign(recent_day_mwh=df["lag_24h_mwh"].where(published, df["lag_48h_mwh"]))


def hide_unpublished_week(df: pd.DataFrame, days_ahead: int) -> pd.DataFrame:
    """On the 7th day ahead, last week's final hours are not published yet either."""
    if days_ahead < 7:
        return df
    published = df["hour_of_day"] < FIRST_UNPUBLISHED_HOUR
    return df.assign(lag_168h_mwh=df["lag_168h_mwh"].where(published, df["lag_336h_mwh"]))


def load_weather() -> pd.DataFrame:
    """The real weather for every hour, including hours with no demand reading."""
    with duckdb.connect(str(DATABASE), read_only=True) as db:
        return db.sql("""
            select ts_utc, temp_f, apparent_temp_f, rh_pct, ghi_wm2
            from fct_demand_features order by ts_utc
        """).df()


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


def correct_forecast(forecast: pd.DataFrame, real: pd.DataFrame, days_ahead: int) -> pd.DataFrame:
    """Shift each forecast by its average miss at that hour over the last 30 known days.

    Both tables are indexed by ts_utc. A forecast made days_ahead days early can only learn
    from days that had already finished by then, so the most recent days are skipped.
    """
    local = forecast.index + UTC_TO_PHOENIX
    corrected = forecast.copy()
    for column in ["temp_f", "apparent_temp_f", "rh_pct", "ghi_wm2"]:
        miss = pd.DataFrame({
            "day": local.normalize(), "hour": local.hour,
            "miss": (real[column].reindex(forecast.index) - forecast[column]).to_numpy(),
        }).pivot(index="day", columns="hour", values="miss").asfreq("D")
        usual_miss = miss.shift(days_ahead + 1).rolling(30, min_periods=20).mean().stack()
        hours = pd.MultiIndex.from_arrays([local.normalize(), local.hour])
        corrected[column] = forecast[column] + usual_miss.reindex(hours).to_numpy()
    corrected["rh_pct"] = corrected["rh_pct"].clip(0, 100)
    corrected["ghi_wm2"] = corrected["ghi_wm2"].clip(lower=0)
    return corrected


def use_weather_forecast(test: pd.DataFrame, past_forecasts: pd.DataFrame,
                         real_weather: pd.DataFrame, days_ahead: int) -> pd.DataFrame:
    """Swap the real weather for the corrected forecast made days_ahead days earlier."""
    forecast = past_forecasts[past_forecasts["days_ahead"] == days_ahead].rename(columns={
        "temperature_2m_f": "temp_f",
        "apparent_temperature_f": "apparent_temp_f",
        "relative_humidity_2m_pct": "rh_pct",
        "shortwave_radiation_wm2": "ghi_wm2",
    }).set_index("ts_utc").sort_index()
    forecast = correct_forecast(forecast, real_weather.set_index("ts_utc"), days_ahead)
    forecast["temp_mean_24h"] = forecast["temp_f"].rolling(24).mean()
    forecast["temp_max_24h"] = forecast["temp_f"].rolling(24).max()
    matched = forecast[WEATHER].reindex(test["ts_utc"])
    if matched.isna().any(axis=None):
        raise ValueError(f"The {days_ahead}-day-ahead weather forecasts have gaps")
    swapped = test.copy()
    swapped[WEATHER] = matched.to_numpy()
    return swapped
