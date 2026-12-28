"""The trained model, in the form that gets saved and loaded."""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class DemandModel:
    """A fitted model that predicts the change in demand from the starting point."""
    model: object
    features: list[str]

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        return rows["start_mwh"].to_numpy() + self.model.predict(rows[self.features])
