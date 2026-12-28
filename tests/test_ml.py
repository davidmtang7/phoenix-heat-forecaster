"""Checks that no model sees anything it could not have known."""
import pandas as pd
import pytest

from phx_heat.ml.evaluate import score
from phx_heat.ml.features import (
    FEATURES,
    TEST_END,
    TEST_START,
    WEATHER,
    add_recent_day,
    split,
    use_weather_forecast,
)


def test_split_is_in_time_order_and_never_overlaps():
    df = pd.DataFrame({"ts_local": pd.date_range("2024-01-01", "2026-06-01", freq="h")})
    train, validation, test = split(df)
    assert train.ts_local.max() < validation.ts_local.min()
    assert validation.ts_local.max() < test.ts_local.min()
    assert test.ts_local.min() == TEST_START
    assert test.ts_local.max() < TEST_END


def test_7_day_model_never_uses_demand_from_the_last_week():
    demand = [f for f in FEATURES["7_day"] if f.endswith("_mwh")]
    assert demand == ["lag_168h_mwh", "lag_336h_mwh"]


@pytest.mark.parametrize("features", FEATURES.values())
def test_the_answer_and_row_labels_are_never_clues(features):
    assert not {"demand_mwh", "is_suspect", "is_110f_plus", "is_110f_day"} & set(features)


def test_unpublished_hours_use_the_day_before_yesterday():
    df = pd.DataFrame({"hour_of_day": [0, 21, 22, 23], "lag_24h_mwh": 100.0,
                       "lag_48h_mwh": 200.0})
    assert add_recent_day(df)["recent_day_mwh"].tolist() == [100, 100, 200, 200]


def past_forecasts(hours):
    return pd.DataFrame({
        "ts_utc": pd.date_range("2025-07-01", periods=hours, freq="h"), "days_ahead": 3,
        "temperature_2m_f": [float(h) for h in range(hours)], "apparent_temperature_f": 1.0,
        "relative_humidity_2m_pct": 2.0, "shortwave_radiation_wm2": 3.0})


def test_weather_forecast_replaces_every_real_weather_clue():
    test = pd.DataFrame({"ts_utc": [pd.Timestamp("2025-07-02 01:00")],
                         **{name: [-999.0] for name in WEATHER}})
    row = use_weather_forecast(test, past_forecasts(30), days_ahead=3).iloc[0]
    assert row[WEATHER].tolist() == [25, 1, 2, 3, 13.5, 25]


def test_missing_weather_forecast_is_an_error():
    test = pd.DataFrame({"ts_utc": [pd.Timestamp("2025-07-09")], **{w: [1.0] for w in WEATHER}})
    with pytest.raises(ValueError, match="gaps"):
        use_weather_forecast(test, past_forecasts(30), days_ahead=3)


def test_score_averages_misses_and_separates_hot_days():
    test = pd.DataFrame({"demand_mwh": [100.0, 200.0], "is_110f_day": [False, True]})
    assert score([[110, 230]], test) == {"all_hours": 20.0, "days_110f": 30.0}
    # Misses of +10 and -10 must not cancel out.
    assert score([[110, 200], [90, 200]], test) == {"all_hours": 5.0, "days_110f": 0.0}
