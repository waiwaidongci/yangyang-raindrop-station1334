"""Find unusual drop-shape frames relative to their own nearby rain regime."""
import numpy as np
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import RobustScaler

from src.domain.numeric import matrix, number


def evaluate(rows, params):
    shape = matrix(rows, ["diameter_mm", "fall_mps", "small_fraction"])
    count = np.log1p(matrix(rows, ["drop_count"]))
    data = RobustScaler().fit_transform(np.column_stack((shape, count)))
    if len(np.unique(data, axis=0)) <= params.neighbors:
        raise ValueError("The number of distinct frame vectors must exceed the neighborhood size.")
    model = LocalOutlierFactor(n_neighbors=params.neighbors)
    model.fit_predict(data)
    scores = -model.negative_outlier_factor_
    flags = scores >= 1.55
    order = np.argsort(-scores, kind="stable")
    return {
        "metrics": {"candidate_fraction": number(flags.mean()), "peak_local_factor": number(scores.max())},
        "diagnostics": {"neighbor_count": params.neighbors, "review_floor": 1.55, "visibility_count_transform": "log1p"},
        "records": [
            {"id": rows[idx]["id"], "local_outlier_factor": number(scores[idx]), "frame_priority": rank,
             "diameter_mm": rows[idx]["diameter_mm"], "review": bool(flags[idx])}
            for rank, idx in enumerate(order, 1)
        ],
    }
