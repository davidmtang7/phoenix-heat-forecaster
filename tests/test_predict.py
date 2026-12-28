from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from phx_heat.ml.features import DAYS_AHEAD, FEATURES
from phx_heat.ml.predict import build_rows, predict, start_from_newest_known
from phx_heat.ml.replay import hottest_week

NOW = datetime(2025, 7, 4, 7, 30)  # 12:30 AM on July 4 in Phoenix
WEATHER = {"temp_f": 100.0, "apparent_temp_f": 100.0, "rh_pct": 20.0, "ghi_wm2": 500.0}
RAW_WEATHER = {"temperature_2m_f": 100.0, "apparent_temperature_f": 100.0,
               "relative_humidity_2m_pct": 20.0, "shortwave_radiation_wm2": 500.0}


def history():
    hours = pd.date_range("2025-05-01", "2025-07-04 07:00", freq="h")
    return pd.DataFrame({"ts_utc": hours, **WEATHER, "temp_mean_24h": 100.0, "mwh": 5000.0})


def run(past=None):
    hours = pd.date_range("2025-05-20", "2025-07-04 23:00", freq="h")
    past_forecasts = pd.concat([
        pd.DataFrame({"ts_utc": hours, "days_ahead": d, **RAW_WEATHER}) for d in DAYS_AHEAD])
    current = pd.DataFrame({
        "ts_utc": pd.date_range("2025-07-03", periods=24 * 10, freq="h"), **RAW_WEATHER})

    class Plus300:
        def predict(self, rows):
            assert not rows[list(FEATURES["7_day"])].isna().any(axis=None)
            return rows["start_mwh"] + 300
    models = dict.fromkeys(FEATURES, Plus300())
    return predict(NOW, history() if past is None else past, set(), past_forecasts, current,
                   models)


def test_predicts_every_hour_after_now_once():
    result = run()
    for forecast, hours in {"24_hour": 24, "7_day": 168}.items():
        times = result.loc[result["forecast"] == forecast, "ts_utc"]
        assert list(times) == list(pd.date_range("2025-07-04 08:00", periods=hours, freq="h"))
    assert (result["predicted_mwh"] == 5300).all()


def test_old_data_is_an_error():
    with pytest.raises(ValueError, match="out of date"):
        run(history()[:-10])


def test_future_rows_get_the_right_calendar_and_past_hours():
    past = history()
    past["mwh"] = np.arange(len(past), dtype=float)
    hour = pd.Timestamp("2025-07-05 06:00")  # 11 PM on Friday July 4 in Phoenix
    row = build_rows(pd.DatetimeIndex([hour]), past, {pd.Timestamp("2025-07-04")}).iloc[0]
    assert (row["hour_of_day"], row["day_of_week"]) == (23, 5)
    assert (row["is_weekend"], row["is_holiday"]) == (0, 1)
    expected = past.set_index("ts_utc")["mwh"]
    for lag in (24, 48, 168, 336):
        assert row[f"lag_{lag}h_mwh"] == expected[hour - pd.Timedelta(f"{lag}h")]


def test_missing_start_steps_back_and_takes_its_weather_too():
    rows = pd.DataFrame({
        "lag_168h_mwh": [1.0, np.nan], "lag_336h_mwh": 2.0,
        "lag_168h_temp_f": 168.0, "lag_336h_temp_f": 336.0,
        "lag_168h_temp_mean_24h": 168.0, "lag_336h_temp_mean_24h": 336.0})
    started = start_from_newest_known(rows, "7_day")
    assert started["start_mwh"].tolist() == [1, 2]
    assert started["start_temp_f"].tolist() == [168, 336]


def test_replay_picks_the_hottest_week():
    hours = pd.date_range("2025-07-01", periods=24 * 30, freq="h")
    hot = (hours >= "2025-07-10") & (hours < "2025-07-17")
    test = pd.DataFrame({"ts_local": hours, "temp_f": np.where(hot, 115.0, 100.0)})
    assert hottest_week(test) == pd.Timestamp("2025-07-10")
