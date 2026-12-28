"""How far off a set of predictions is, on average (MAE, in MWh)."""
import numpy as np
import pandas as pd

from phx_heat.ml.features import TARGET


def score(predictions: list, test: pd.DataFrame) -> dict[str, float]:
    """Average miss over all hours, and over hours on days that reached 110F.

    Several predictions of the same hours (one per day ahead) are scored separately and
    their misses averaged. Hot days are always chosen by the real temperature.
    """
    actual = test[TARGET].to_numpy()
    misses = np.mean([np.abs(np.asarray(p) - actual) for p in predictions], axis=0)
    hot = test["is_110f_day"].to_numpy(dtype=bool)
    return {"all_hours": round(float(misses.mean()), 1),
            "days_110f": round(float(misses[hot].mean()), 1)}
