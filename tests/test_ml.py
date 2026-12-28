"""Checks that no model sees anything it could not have known."""
import numpy as np
import pandas as pd
import pytest

from phx_heat.ml.evaluate import score
from phx_heat.ml.features import (
    FEATURES,
    TEST_END,
    TEST_START,
    WEATHER,
    add_temp_change,
    set_starting_point,
    split,
    use_weather_forecast,
)
from phx_heat.ml.model import DemandModel
from phx_heat.ml.train import recent_years_count_more


def test_split_is_in_time_order_and_never_overlaps():
    df = pd.DataFrame({"ts_local": pd.date_range("2024-01-01", "2026-06-01", freq="h")})
    train, validation, test = split(df)
    assert train.ts_local.max() < validation.ts_local.min()
    assert validation.ts_local.max() < test.ts_local.min()
    assert test.ts_local.min() == TEST_START
    assert test.ts_local.max() < TEST_END


def test_7_day_model_never_uses_demand_from_the_last_week():
    demand = [f for f in FEATURES["7_day"] if f.endswith("_mwh")]
    assert demand == ["start_mwh", "lag_336h_mwh"]


@pytest.mark.parametrize("features", FEATURES.values())
def test_the_answer_and_row_labels_are_never_clues(features):
    assert not {"demand_mwh", "is_suspect", "is_110f_plus", "is_110f_day"} & set(features)


def past_readings():
    """Each value shows how many hours back it came from."""
    lags = {f"lag_{h}h_{name}": float(h) for h in (24, 48, 168, 336)
            for name in ("mwh", "temp_f", "temp_mean_24h")}
    return pd.DataFrame({"hour_of_day": [0, 21, 22, 23], **lags})


@pytest.mark.parametrize("forecast, days_ahead, expected", [
    ("24_hour", 1, [24, 24, 48, 48]),
    ("7_day", 1, [168, 168, 168, 168]),
    ("7_day", 7, [168, 168, 336, 336]),
])
def test_starting_point_is_always_published_in_time(forecast, days_ahead, expected):
    rows = set_starting_point(past_readings(), forecast, days_ahead)
    for name in ("start_mwh", "start_temp_f", "start_temp_mean_24h"):
        assert rows[name].tolist() == expected


def test_temp_change_uses_the_weather_the_model_was_given():
    rows = pd.DataFrame({"temp_f": [108.0], "start_temp_f": [100.0],
                         "temp_mean_24h": [95.0], "start_temp_mean_24h": [97.0]})
    changed = add_temp_change(rows).iloc[0]
    assert (changed["temp_change_f"], changed["temp_mean_change_f"]) == (8, -2)


def test_an_hour_from_a_year_ago_counts_half():
    rows = pd.DataFrame({"ts_local": pd.to_datetime(["2024-01-01", "2024-12-31"])})
    assert recent_years_count_more(rows).tolist() == [0.5, 1]


HOURS = pd.date_range("2025-05-01 07:00", periods=24 * 60, freq="h")  # 60 Phoenix days


def forecasts(days_ahead=1):
    return pd.DataFrame({
        "ts_utc": HOURS, "days_ahead": days_ahead, "temperature_2m_f": 100.0,
        "apparent_temperature_f": 100.0, "relative_humidity_2m_pct": 20.0,
        "shortwave_radiation_wm2": 500.0})


def real_weather(temp):
    return pd.DataFrame({"ts_utc": HOURS, "temp_f": temp, "apparent_temp_f": 100.0,
                         "rh_pct": 20.0, "ghi_wm2": 500.0})


def rows_at(*times):
    return pd.DataFrame({"ts_utc": pd.to_datetime(times), **{w: -999.0 for w in WEATHER}})


def test_weather_forecast_is_corrected_by_its_usual_miss():
    row = use_weather_forecast(rows_at("2025-06-20 12:00"), forecasts(), real_weather(104.0), 1)
    assert row[WEATHER].iloc[0].tolist() == pytest.approx([104, 100, 20, 500, 104, 104])


@pytest.mark.parametrize("days_ahead", [1, 7])
def test_correction_never_uses_days_that_had_not_finished(days_ahead):
    """Real weather that changes after the forecast was made must not affect it."""
    target = pd.Timestamp("2025-06-20 12:00")  # 5 AM on June 20 in Phoenix
    first_unknown = pd.Timestamp("2025-06-20 07:00") - pd.Timedelta(f"{days_ahead}D")
    temps = np.where(HOURS < first_unknown, 100.0, 150.0)
    row = use_weather_forecast(rows_at(target), forecasts(days_ahead), real_weather(temps),
                               days_ahead)
    assert row["temp_f"].iloc[0] == pytest.approx(100)


def test_missing_weather_forecast_is_an_error():
    with pytest.raises(ValueError, match="gaps"):
        use_weather_forecast(rows_at("2025-09-09"), forecasts(), real_weather(100.0), 1)


def test_model_adds_its_predicted_change_to_the_starting_point():
    class AlwaysPlus300:
        def predict(self, rows):
            return np.full(len(rows), 300.0)
    model = DemandModel(AlwaysPlus300(), ["temp_f"])
    rows = pd.DataFrame({"temp_f": [100.0], "start_mwh": [7000.0]})
    assert model.predict(rows).tolist() == [7300]


def test_score_averages_misses_and_separates_hot_days():
    test = pd.DataFrame({"demand_mwh": [100.0, 200.0], "is_110f_day": [False, True]})
    assert score([[110, 230]], test) == {"all_hours": 20.0, "days_110f": 30.0}
    # Misses of +10 and -10 must not cancel out.
    assert score([[110, 200], [90, 200]], test) == {"all_hours": 5.0, "days_110f": 0.0}
