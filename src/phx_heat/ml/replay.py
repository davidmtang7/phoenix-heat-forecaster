"""Replay the hottest week of the test period: what the tested 7-day model would have said.

    python -m phx_heat.ml.replay

The week is chosen by temperature only, never by how well the model did.
"""
import joblib
import pandas as pd

from phx_heat.config import ROOT
from phx_heat.extract.past_forecasts import PATH as PAST_FORECASTS
from phx_heat.ml.evaluate import score
from phx_heat.ml.features import (
    DAYS_AHEAD,
    add_temp_change,
    load_table,
    load_weather,
    set_starting_point,
    split,
    use_weather_forecast,
)
from phx_heat.ml.train import MODELS_FOLDER

PATH = ROOT / "data" / "predictions" / "replay.parquet"


def hottest_week(test: pd.DataFrame) -> pd.Timestamp:
    """First day of the 7 days in a row with the highest average daily high."""
    daily_high = test.groupby(test["ts_local"].dt.normalize())["temp_f"].max().asfreq("D")
    return daily_high.rolling(7).mean().idxmax() - pd.Timedelta("6D")


def main() -> None:
    test = split(load_table())[2]
    model = joblib.load(MODELS_FOLDER / "7_day_lightgbm.joblib")
    past_forecasts, real_weather = pd.read_parquet(PAST_FORECASTS), load_weather()
    first_day, days = hottest_week(test), []
    for ahead in DAYS_AHEAD:
        day = first_day + pd.Timedelta(f"{ahead - 1}D")
        rows = set_starting_point(test[test["ts_local"].dt.normalize() == day], "7_day", ahead)
        ready = add_temp_change(use_weather_forecast(rows, past_forecasts, real_weather, ahead))
        days.append(rows.assign(days_ahead=ahead, forecast_temp_f=ready["temp_f"],
                                predicted_mwh=model.predict(ready).round(1)))
    week = pd.concat(days, ignore_index=True)
    PATH.parent.mkdir(parents=True, exist_ok=True)
    week[["ts_utc", "ts_local", "days_ahead", "demand_mwh", "predicted_mwh", "lag_168h_mwh",
          "temp_f", "forecast_temp_f", "is_110f_day"]].to_parquet(PATH, index=False)

    daily = week.groupby(week["ts_local"].dt.date).agg(
        real_peak=("demand_mwh", "max"), predicted_peak=("predicted_mwh", "max"),
        last_week_peak=("lag_168h_mwh", "max"), high_f=("temp_f", "max"))
    print(daily.round(1).to_string())
    print("Average miss, model:    ", score([week["predicted_mwh"]], week)["all_hours"])
    print("Average miss, last week:", score([week["lag_168h_mwh"]], week)["all_hours"])


if __name__ == "__main__":
    main()
