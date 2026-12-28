from datetime import date, datetime

import pandas as pd
import responses

from phx_heat.extract import weather
from phx_heat.extract.run import combine_weather


def reply(url, times, temps):
    responses.get(url, json={"hourly": {
        "time": times, **{name: temps for name in weather.COLUMNS}}})


@responses.activate
def test_long_history_is_split_without_gaps_or_overlap():
    reply(weather.ARCHIVE_URL, ["2023-01-01T00:00"], [50.0])
    weather.fetch_weather_history(date(2023, 1, 1), date(2024, 12, 31))
    asked = [(c.request.params["start_date"], c.request.params["end_date"])
             for c in responses.calls]
    assert asked == [("2023-01-01", "2024-01-01"), ("2024-01-02", "2024-12-31")]


@responses.activate
def test_hours_without_data_are_dropped():
    reply(weather.FORECAST_URL, ["2025-07-01T00:00", "2025-07-01T01:00"], [110, None])
    df = weather.fetch_weather_forecast()
    assert len(df) == 1
    assert df["source_api"].tolist() == ["forecast"]


def test_future_hours_are_never_saved_as_observed():
    def table(source):
        return pd.DataFrame({"ts_utc": pd.date_range("2025-07-01", periods=24, freq="h"),
                             "source_api": source})
    df = combine_weather(table("archive"), table("forecast"), date(2025, 7, 1),
                         datetime(2025, 7, 1, 5, 30))
    assert df["ts_utc"].max() == pd.Timestamp("2025-07-01 05:00")
    assert len(df) == 12  # hours 0 to 5, from each source


@responses.activate
def test_past_forecasts_average_the_weather_services():
    hourly = {"time": ["2025-07-01T00:00"]}
    for value, service in zip([100, 104, 108], weather.WEATHER_SERVICES, strict=True):
        hourly |= {f"{name}_previous_day3_{service}": [value] for name in weather.COLUMNS}
    responses.get(weather.PREVIOUS_RUNS_URL, json={"hourly": hourly})
    df = weather.fetch_past_forecasts(date(2025, 7, 1), date(2025, 7, 1), days_ahead=3)
    assert df["temperature_2m_f"].tolist() == [104]
