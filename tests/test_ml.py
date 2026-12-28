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
    add_recent_day,
    hide_unpublished_week,
    split,
    use_weather_forecast,
)
from phx_heat.ml.model import DemandModel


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


def test_last_hours_of_the_7th_day_use_two_weeks_ago():
    df = pd.DataFrame({"hour_of_day": [21, 22], "lag_168h_mwh": 100.0, "lag_336h_mwh": 200.0})
    assert hide_unpublished_week(df, 6)["lag_168h_mwh"].tolist() == [100, 100]
    assert hide_unpublished_week(df, 7)["lag_168h_mwh"].tolist() == [100, 200]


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
    model = DemandModel(AlwaysPlus300(), ["temp_f"], "lag_168h_mwh")
    rows = pd.DataFrame({"temp_f": [100.0], "lag_168h_mwh": [7000.0]})
    assert model.predict(rows).tolist() == [7300]


def test_score_averages_misses_and_separates_hot_days():
    test = pd.DataFrame({"demand_mwh": [100.0, 200.0], "is_110f_day": [False, True]})
    assert score([[110, 230]], test) == {"all_hours": 20.0, "days_110f": 30.0}
    # Misses of +10 and -10 must not cancel out.
    assert score([[110, 200], [90, 200]], test) == {"all_hours": 5.0, "days_110f": 0.0}
