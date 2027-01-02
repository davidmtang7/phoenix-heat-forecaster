import pandas as pd
import pytest

from phx_heat.export import last_week

FIRST = pd.Timestamp("2026-12-29")


def saved(day):
    """A forecast saved on the given day, and a 24-hour one that should be ignored."""
    hours = pd.date_range(FIRST + pd.Timedelta(days=day), periods=168, freq="h")
    week = pd.DataFrame({"forecast": "7_day", "ts_utc": hours,
                         "ts_local": hours - pd.Timedelta("7h"), "run_ts_utc": hours[0],
                         "predicted_mwh": 4000.0 + day, "temp_f": 60.0})
    return pd.concat([week, week.head(24).assign(forecast="24_hour")])


def reported(until):
    hours = pd.date_range(FIRST - pd.Timedelta("7D"), until, freq="h")
    return pd.DataFrame({"ts_utc": hours, "demand_mwh": range(len(hours)), "temp_f": 50.0,
                         "srp_forecast_mwh": 3900.0})


def test_uses_the_newest_forecast_that_has_fully_happened():
    runs = [saved(day) for day in range(10)]
    week = last_week(runs, reported("2027-01-06 23:00"))  # the day-2 forecast just finished
    assert len(week) == 168
    assert (week["predicted_mwh"] == 4002).all()
    assert (week["demand_mwh"] - week["lag_168h_mwh"] == 168).all()
    assert (week["srp_forecast_mwh"] == 3900).all()
    assert (week["temp_f"] == 50).all() and (week["forecast_temp_f"] == 60).all()


def test_before_a_full_week_it_shows_the_first_forecast_so_far():
    week = last_week([saved(0), saved(1)], reported("2026-12-30 23:00"))
    assert len(week) == 48
    assert (week["predicted_mwh"] == 4000).all()


@pytest.mark.parametrize("column", ["demand_mwh", "srp_forecast_mwh"])
def test_hours_not_reported_yet_do_not_count_as_happened(column):
    late = reported("2027-01-04 23:00")
    late.loc[late.index[-5:], column] = None
    assert len(last_week([saved(0)], late)) == 163


def test_nothing_to_compare_yet_is_empty():
    assert last_week([saved(0)], reported("2026-12-28 20:00")).empty
