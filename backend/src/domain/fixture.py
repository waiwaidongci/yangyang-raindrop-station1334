"""Generate the deterministic synthetic observation batch."""
import numpy as np


def observation(i, rng):
    group = i % 2
    odd = i in (10, 43, 88, 119, 154)
    return {"diameter_mm": rng.normal((0.73, 2.9)[group], 0.09),
            "fall_mps": rng.normal((2.1, 7.5)[group], 0.25) + odd * 3,
            "small_fraction": rng.normal((0.79, 0.23)[group], 0.037),
            "drop_count": int(rng.normal((220, 1040)[group], 45))}


def sample_rows():
    rng = np.random.default_rng(570)
    rows = []
    for i in range(180):
        measurements = observation(i, rng)
        values = {key: value.item() if isinstance(value, np.generic) else value for key, value in measurements.items()}
        rows.append({"id": f"raindro-{i + 1:03d}", **values})
    return rows
