"""Train the demand models and score them on the test months.

    python -m phx_heat.ml.train
"""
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
    STARTING_POINT,
    TARGET,
    hide_unpublished_week,
    load_table,
    load_weather,
    split,
    use_weather_forecast,
)
from phx_heat.ml.model import DemandModel

MODELS_FOLDER = ROOT / "data" / "models"
METRICS_FILE = ROOT / "docs" / "metrics.json"

LIGHTGBM_SETTINGS = {
    "objective": "regression", "learning_rate": 0.03, "num_leaves": 63,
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


def fit_models(train: pd.DataFrame, validation: pd.DataFrame, features: list[str],
               starting_point: str) -> tuple[dict[str, DemandModel], dict[str, dict]]:
    """Compare on validation, then refit on train and validation together."""
    def change(rows):
        return rows[TARGET] - rows[starting_point]

    train = train.dropna(subset=[starting_point])
    validation = validation.dropna(subset=[starting_point])
    trees = lgb.LGBMRegressor(n_estimators=3000, **LIGHTGBM_SETTINGS)
    trees.fit(train[features], change(train),
              eval_set=[(validation[features], change(validation))], eval_metric="l1",
              callbacks=[lgb.early_stopping(100, verbose=False)])
    linear = linear_model(features).fit(train[features], change(train))
    validation_scores = {
        name: score([DemandModel(model, features, starting_point).predict(validation)], validation)
        for name, model in (("lightgbm", trees), ("linear", linear))
    }

    both = pd.concat([train, validation])
    final_trees = lgb.LGBMRegressor(n_estimators=trees.best_iteration_, **LIGHTGBM_SETTINGS)
    final = {
        "lightgbm": final_trees.fit(both[features], change(both)),
        "linear": linear_model(features).fit(both[features], change(both)),
    }
    return ({name: DemandModel(model, features, starting_point) for name, model in final.items()},
            validation_scores)


def main() -> None:
    train, validation, test = split(load_table())
    # Every method is scored on the same hours, so both simple guesses must always exist.
    test = test.dropna(subset=["recent_day_mwh", "lag_168h_mwh", "lag_336h_mwh"])
    past_forecasts, real_weather = pd.read_parquet(PAST_FORECASTS), load_weather()
    MODELS_FOLDER.mkdir(parents=True, exist_ok=True)

    # What each forecast could have known, for each number of days ahead it covers.
    known = {
        "24_hour": {1: test},
        "7_day": {d: hide_unpublished_week(test, d) for d in DAYS_AHEAD},
    }
    results = {
        "rows": {"train": len(train), "validation": len(validation), "test": len(test)},
        "test_period": [str(test["ts_local"].min()), str(test["ts_local"].max())],
        "times_test_was_scored": 2,
        "simple_guesses": {
            "copy_yesterday": score([test["recent_day_mwh"]], test),
            "copy_last_week": score(
                [rows["lag_168h_mwh"] for rows in known["7_day"].values()], test),
        },
    }
    for forecast, features in FEATURES.items():
        models, validation_scores = fit_models(train, validation, features,
                                               STARTING_POINT[forecast])
        with_forecast = [use_weather_forecast(rows, past_forecasts, real_weather, days)
                         for days, rows in known[forecast].items()]
        results[forecast] = {"validation_real_weather": validation_scores}
        for name, model in models.items():
            joblib.dump(model, MODELS_FOLDER / f"{forecast}_{name}.joblib")
            results[forecast][name] = {
                "real_weather": score(
                    [model.predict(rows) for rows in known[forecast].values()], test),
                "weather_forecast": score([model.predict(rows) for rows in with_forecast], test),
            }
    METRICS_FILE.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
