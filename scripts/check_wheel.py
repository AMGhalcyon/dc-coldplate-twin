"""Check an installed dcct wheel from outside the checkout (decisions.md D48).

    python -I check_wheel.py          # with the Python of the environment that has the wheel

Loads the committed surrogate from the installed files and predicts the golden rack. Needs torch
and the scikit-learn version the model's sidecar records.
"""

import sys

import numpy as np
import pandas as pd

from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack
from dcct.surrogate.checks import predict_candidate
from dcct.surrogate.models import load_model


def main() -> int:
    if REPO_ROOT.name != "_files":  # a checkout or an editable install reads the repository
        print(f"dcct reads {REPO_ROOT}, not the files inside an installed wheel")
        return 1
    golden = load_config()["golden_rack_inputs"]
    inputs = {k: v for k, v in golden.items() if not k.startswith("_")}
    model = load_model(REPO_ROOT / "models" / "surrogate_final_v1.joblib")
    predicted = predict_candidate(model, pd.DataFrame([inputs]))["T_j_max"].iloc[0]
    solved = solve_rack(inputs, load_config())["T_j_max"]
    print(f"files from {REPO_ROOT}\nchip temperature: surrogate {predicted:.3f} °C, "
          f"solver {solved:.3f} °C")
    return 0 if np.isfinite(predicted) else 1


if __name__ == "__main__":
    sys.exit(main())
