"""The trained model, in the form that gets saved and loaded."""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class DemandModel:
    """A fitted model, plus the past reading its predicted change is added to."""
    model: object
    features: list[str]
    starting_point: str

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        return rows[self.starting_point].to_numpy() + self.model.predict(rows[self.features])
