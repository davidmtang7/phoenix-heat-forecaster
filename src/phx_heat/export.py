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


def newest_predictions() -> pd.DataFrame:
    return pd.read_parquet(max(PREDICTIONS_FOLDER.glob("run_dt=*")) / "data.parquet")


def main() -> None:
    with duckdb.connect(str(DATABASE), read_only=True) as db:
        tables = {
            "forecast": newest_predictions(),
            "heat_curve": db.sql(HEAT_CURVE).df(),
            "data_check": db.sql(DATA_CHECK).df(),
        }
    APP_FOLDER.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        (APP_FOLDER / f"{name}.parquet").write_bytes(to_parquet_bytes(table))
        print(f"{name}: {len(table)} rows")


if __name__ == "__main__":
    main()
