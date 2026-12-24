"""Sobol input sample over the SPEC §9 ranges, for the dataset and for V6 (decisions.md D25)."""

import numpy as np
import pandas as pd
from scipy.stats import qmc

from dcct.physics.solve_rack import REQUIRED_INPUTS

DATASET_LOG2_N = 15      # SPEC §9: N = 2^15 = 32 768
DATASET_SEED = 20261214  # not V5/V6's seed, so V6's points are not the dataset's first rows (D25)


def sobol_inputs(bounds: dict, log2_n: int, seed: int) -> pd.DataFrame:
    """Scrambled Sobol sample of the ``solve_rack`` inputs (SPEC §9).

    Args:
        bounds: ``config/sampling_bounds.json``; units per entry.
        log2_n: the sample has 2^log2_n rows [-].
        seed: scrambling seed [-].

    Returns:
        DataFrame: one row per case, columns ``REQUIRED_INPUTS``, all float64 [units as in
        ``solve_rack``]. ``gpus_in_series`` takes its first value where its Sobol coordinate
        is below that value's weight.
    """
    continuous = REQUIRED_INPUTS[:-1]  # the last input is the categorical gpus_in_series
    x = qmc.Sobol(d=len(REQUIRED_INPUTS), scramble=True, seed=seed).random_base2(log2_n)
    sample = pd.DataFrame({k: bounds[k]["min"] + x[:, i] * (bounds[k]["max"] - bounds[k]["min"])
                           for i, k in enumerate(continuous)})
    topology = bounds["gpus_in_series"]
    first, second = topology["values"]
    sample["gpus_in_series"] = np.where(x[:, -1] < topology["weights"][0], first, second)
    return sample.astype(float)


def uniform_inputs(bounds: dict, n: int, seed: int) -> pd.DataFrame:
    """Independent uniform draws of the ``solve_rack`` inputs over the sampling box (D34).

    Independent points, unlike ``sobol_inputs``, so binomial intervals apply to counts on them.

    Args:
        bounds: ``config/sampling_bounds.json``; units per entry.
        n: number of rows [-].
        seed: seed [-].

    Returns:
        DataFrame: one row per case, columns ``REQUIRED_INPUTS``, all float64 [units as in
        ``solve_rack``]. ``gpus_in_series`` is drawn with its weights.
    """
    rng = np.random.default_rng(seed)
    sample = pd.DataFrame({k: rng.uniform(bounds[k]["min"], bounds[k]["max"], n)
                           for k in REQUIRED_INPUTS[:-1]})
    topology = bounds["gpus_in_series"]
    sample["gpus_in_series"] = rng.choice(topology["values"], n, p=topology["weights"])
    return sample.astype(float)
