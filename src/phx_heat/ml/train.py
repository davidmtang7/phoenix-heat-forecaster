"""Train the demand models and score them on the test months.

    python -m phx_heat.ml.train --validate-only   (compare ideas, never scores the test)
    python -m phx_heat.ml.train
    python -m phx_heat.ml.train --live            (retrain on every good month for live use)
"""
import argparse
import json

import joblib
import lightgbm as lgb
import pandas as pd
from sklearn.compose import make_column_transformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder

from phx_heat.config import ROOT
from phx_heat.extract.past_forecasts import PATH as PAST_FORECASTS
from phx_heat.ml.evaluate import score
from phx_heat.ml.features import (
    DAYS_AHEAD,
    FEATURES,
    TARGET,
    add_temp_change,
    load_table,
    load_weather,
    set_starting_point,
    split,
    use_weather_forecast,
)
from phx_heat.ml.model import DemandModel

MODELS_FOLDER = ROOT / "data" / "models"
METRICS_FILE = ROOT / "docs" / "metrics.json"

LIGHTGBM_SETTINGS = {
    # "quantile" at 0.6 treats predicting too low as 1.5 times worse than too high.
    "objective": "quantile", "alpha": 0.6, "learning_rate": 0.03, "num_leaves": 63,
    "min_child_samples": 50, "subsample": 0.8, "subsample_freq": 1, "colsample_bytree": 0.8,
    "random_state": 42, "n_jobs": 4, "deterministic": True, "force_row_wise": True,
    "verbose": -1,
}


def degrees_above_75(temps: pd.DataFrame) -> pd.DataFrame:
    """Demand is flat below about 75F and climbs above it."""
    return (temps - 75).clip(lower=0)


def linear_model(features: list[str]):
    one_hot = ["hour_of_day", "day_of_week"]
    return make_pipeline(
        make_column_transformer(
            (OneHotEncoder(), one_hot),
            (FunctionTransformer(degrees_above_75), ["temp_f", "temp_mean_24h"]),
            (SimpleImputer(strategy="median"), [f for f in features if f not in one_hot]),
        ),
        LinearRegression(),
    )


def recent_years_count_more(rows: pd.DataFrame) -> pd.Series:
    """An hour one year older than the newest counts half as much."""
    age_in_days = (rows["ts_local"].max() - rows["ts_local"]).dt.days
    return 0.5 ** (age_in_days / 365)


def change(rows: pd.DataFrame) -> pd.Series:
    return rows[TARGET] - rows["start_mwh"]


def fit_trees(rows: pd.DataFrame, features: list[str], n_estimators: int,
              **early_stopping) -> lgb.LGBMRegressor:
    return lgb.LGBMRegressor(n_estimators=n_estimators, **LIGHTGBM_SETTINGS).fit(
        rows[features], change(rows), sample_weight=recent_years_count_more(rows),
        **early_stopping)


def evaluate(models: dict[str, DemandModel], rows: pd.DataFrame, forecast: str,
             past_forecasts: pd.DataFrame, real_weather: pd.DataFrame) -> dict:
    """Score every model and simple guess on the same hours, with both kinds of weather."""
    rows = rows.dropna(subset=["lag_24h_mwh", "lag_48h_mwh", "lag_168h_mwh", "lag_336h_mwh"])
    days = [1] if forecast == "24_hour" else DAYS_AHEAD
    known = {d: set_starting_point(rows, forecast, d) for d in days}
    results = {
        "hours": len(rows),
        "copy_last_week": score([rows["lag_168h_mwh"]], rows),
        "copy_starting_point": score([k["start_mwh"] for k in known.values()], rows),
    }
    for name, model in models.items():
        results[name] = {
            "real_weather": score(
                [model.predict(add_temp_change(k)) for k in known.values()], rows),
            "weather_forecast": score(
                [model.predict(add_temp_change(
                    use_weather_forecast(k, past_forecasts, real_weather, d)))
                 for d, k in known.items()], rows),
        }
    return results


def train_live_models() -> None:
    """The tested recipe, refit on every good month including the test months. Not scored."""
    rows = load_table()
    for forecast, features in FEATURES.items():
        tested = joblib.load(MODELS_FOLDER / f"{forecast}_lightgbm.joblib")
        learn = add_temp_change(set_starting_point(rows, forecast)).dropna(subset=["start_mwh"])
        model = DemandModel(fit_trees(learn, features, tested.model.n_estimators), features)
        joblib.dump(model, MODELS_FOLDER / f"{forecast}_live.joblib")
        print(f"{forecast}: learned from {len(learn):,} hours, through {learn['ts_local'].max()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-only", action="store_true",
                        help="compare ideas on the validation year without scoring the test")
    parser.add_argument("--live", action="store_true",
                        help="refit the tested recipe on every good month for live predictions")
    args = parser.parse_args()
    if args.live:
        train_live_models()
        return

    train, validation, test = split(load_table())
    weather = pd.read_parquet(PAST_FORECASTS), load_weather()
    MODELS_FOLDER.mkdir(parents=True, exist_ok=True)
    results = {"times_test_was_scored": 3, "validation": {}, "test": {}}

    for forecast, features in FEATURES.items():
        def prepare(rows, forecast=forecast):
            return add_temp_change(set_starting_point(rows, forecast)).dropna(subset=["start_mwh"])

        learn, compare = prepare(train), prepare(validation)
        trees = fit_trees(learn, features, 3000,
                          eval_set=[(compare[features], change(compare))], eval_metric="l1",
                          callbacks=[lgb.early_stopping(100, verbose=False)])
        candidates = {
            "lightgbm": DemandModel(trees, features),
            "linear": DemandModel(linear_model(features).fit(learn[features], change(learn)),
                                  features),
        }
        results["validation"][forecast] = evaluate(candidates, validation, forecast, *weather)
        if args.validate_only:
            continue

        # Refit on every month before the test, then score the test.
        both = pd.concat([learn, compare])
        final = {
            "lightgbm": DemandModel(fit_trees(both, features, trees.best_iteration_), features),
            "linear": DemandModel(linear_model(features).fit(both[features], change(both)),
                                  features),
        }
        results["test"][forecast] = evaluate(final, test, forecast, *weather)
        for name, model in final.items():
            joblib.dump(model, MODELS_FOLDER / f"{forecast}_{name}.joblib")

    if args.validate_only:
        print(json.dumps(results["validation"], indent=2))
        return
    METRICS_FILE.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results["test"], indent=2))


if __name__ == "__main__":
    main()
