"""Write the small files the dashboard reads. Run after predicting.

    python -m phx_heat.export
"""
import duckdb
import pandas as pd

from phx_heat.config import ROOT
from phx_heat.io_local import to_parquet_bytes
from phx_heat.ml.features import DATABASE
from phx_heat.ml.predict import PREDICTIONS_FOLDER

APP_FOLDER = ROOT / "data" / "app"

HEAT_CURVE = """
    select
        2 * floor(temp_f / 2) as temp_f,  -- 2-degree steps
        count(*) as hours,
        median(demand_mwh) as median_mwh,
        quantile_cont(demand_mwh, 0.1) as low_mwh,
        quantile_cont(demand_mwh, 0.9) as high_mwh
    from int_hourly_demand_weather
    where not is_suspect and demand_mwh is not null and ts_local >= timestamp '2023-01-01'
    group by 1
    having count(*) >= 20
    order by 1
"""

# Compares only hours that have both numbers.
DATA_CHECK = """
    select
        date_trunc('month', h.ts_local) as month,
        avg(h.demand_mwh) as reported_mwh,
        avg(s.srp_forecast_mwh) as srp_forecast_mwh
    from int_hourly_demand_weather as h
    join stg_srp_day_ahead as s on s.ts_utc = h.ts_utc
    where h.demand_mwh is not null and s.srp_forecast_mwh is not null
        and h.ts_local >= timestamp '2025-01-01'
    group by 1
    order by 1
"""

REPORTED = """
    select h.ts_utc, h.demand_mwh, h.temp_f, s.srp_forecast_mwh
    from int_hourly_demand_weather as h
    left join stg_srp_day_ahead as s on s.ts_utc = h.ts_utc
    order by h.ts_utc
"""


def saved_predictions() -> list[pd.DataFrame]:
    """Every day's saved predictions, oldest first."""
    return [pd.read_parquet(folder / "data.parquet")
            for folder in sorted(PREDICTIONS_FOLDER.glob("run_dt=*"))]


def last_week(runs: list[pd.DataFrame], reported: pd.DataFrame) -> pd.DataFrame:
    """The newest saved 7-day forecast whose hours have all been reported, next to the reports.

    Until a full week has passed since the first saved forecast, this is that first forecast
    with only the hours reported so far.
    """
    # SRP sometimes leaves out a day of forecasts, so end at an hour that has both numbers.
    newest = reported.dropna(subset=["demand_mwh", "srp_forecast_mwh"])["ts_utc"].max()
    weeks = [run[run["forecast"] == "7_day"] for run in runs]
    finished = [week for week in weeks if week["ts_utc"].max() <= newest]
    week = finished[-1] if finished else weeks[0]
    week = week[week["ts_utc"] <= newest].rename(columns={"temp_f": "forecast_temp_f"})
    known = reported.set_index("ts_utc")
    week_before = known["demand_mwh"].reindex(week["ts_utc"] - pd.Timedelta("168h"))
    return week.assign(
        demand_mwh=known["demand_mwh"].reindex(week["ts_utc"]).to_numpy(),
        temp_f=known["temp_f"].reindex(week["ts_utc"]).to_numpy(),
        srp_forecast_mwh=known["srp_forecast_mwh"].reindex(week["ts_utc"]).to_numpy(),
        lag_168h_mwh=week_before.to_numpy(),
    )[["ts_utc", "ts_local", "run_ts_utc", "demand_mwh", "predicted_mwh", "srp_forecast_mwh",
       "lag_168h_mwh", "temp_f", "forecast_temp_f"]].reset_index(drop=True)


def main() -> None:
    runs = saved_predictions()
    with duckdb.connect(str(DATABASE), read_only=True) as db:
        tables = {
            "forecast": runs[-1],
            "last_week": last_week(runs, db.sql(REPORTED).df()),
            "heat_curve": db.sql(HEAT_CURVE).df(),
            "data_check": db.sql(DATA_CHECK).df(),
        }
    APP_FOLDER.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        (APP_FOLDER / f"{name}.parquet").write_bytes(to_parquet_bytes(table))
        print(f"{name}: {len(table)} rows")


if __name__ == "__main__":
    main()
