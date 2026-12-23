"""Residual-hybrid T_j_max: a base estimate plus a GBM on (truth − base) (SPEC §10 model 4; D33).

The three candidates of D32, each on the seven raw inputs ``T_J_FEATURES``:

- ``0d_monotone``: 0-D physics base, residual constrained on +R''_TIM and −V_fws_frac only. The
  sum keeps both signs, because the 0-D T_j_max rises with R''_TIM and ignores V_fws_frac.
- ``0d_free``: 0-D physics base, unconstrained residual.
- ``ridge_free``: ridge (D31 pipeline) base, unconstrained residual.

``ridge`` alone is returned too, as the reference.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from dcct.surrogate.evaluate import evaluate_predictions
from dcct.surrogate.features import build_features, physics_0d
from dcct.surrogate.gbm import T_J_FEATURES, _fit_one, monotonicity_sweeps
from dcct.surrogate.models import RidgeSurrogate, tune_alphas
from dcct.surrogate.train import _rmse, _solved, make_splits

CONSTRAINTS = {"R_tim_Kcm2W": 1, "V_fws_frac": -1}
CANDIDATES = {"0d_monotone": ("0d", CONSTRAINTS), "0d_free": ("0d", None),
              "ridge_free": ("ridge", None)}
REFERENCE = "ridge"


@dataclass(frozen=True)
class HybridModel:
    """``base(inputs)`` [°C] plus the residual regressor's prediction [K], if there is one."""

    base: Callable[[pd.DataFrame], np.ndarray]
    residual: object = None

    def predict_t_j(self, inputs: pd.DataFrame) -> np.ndarray:
        """T_j_max [°C] from the raw solver inputs (``INPUT_COLUMNS``)."""
        T_j_C = self.base(inputs)
        if self.residual is None:
            return T_j_C
        return T_j_C + self.residual.predict(inputs[list(T_J_FEATURES)])


def _base_0d(inputs: pd.DataFrame, cfg: dict, scfg: dict) -> np.ndarray:
    return physics_0d(inputs, cfg, scfg)["T_j_max"].to_numpy()


def _base_ridge(inputs: pd.DataFrame, ridge: RidgeSurrogate, cfg: dict) -> np.ndarray:
    return ridge.predict(build_features(inputs, cfg))["T_j_max"].to_numpy()


def comparison_splits(df: pd.DataFrame, scfg: dict) -> dict[str, dict[str, np.ndarray]]:
    """Train and validation rows of every split, without any random-split test row (D33).

    The random split decides the comparison; the other splits' validation bands are information
    only, and dropping the random test rows from them keeps the acceptance rows unseen.

    Args:
        df: stored dataset rows [-].
        scfg: ``config/surrogate.json``.

    Returns:
        {split name: {"train", "val": sorted positions}}; there is no ``test`` entry.
    """
    splits = make_splits(df, scfg)
    held_out = splits["random"]["test"]
    return {name: {k: np.setdiff1d(split[k], held_out) for k in ("train", "val")}
            for name, split in splits.items()}


def fit_hybrid(features: pd.DataFrame, df: pd.DataFrame, split: dict[str, np.ndarray], cfg: dict,
               scfg: dict, n_jobs: int = 1) -> tuple[dict, dict, dict[str, float]]:
    """The three candidates and the ridge reference on one split (solved rows only).

    Args:
        features: ``build_features(df)``, every row [-].
        df: stored dataset rows [-].
        split: only ``train`` and ``val`` are read.
        cfg: full config.
        scfg: ``config/surrogate.json`` (``gbm``, ``alphas``, ``seed``).
        n_jobs: residual regressors fitted at once [-].

    Returns:
        (models refit on train + validation, models fitted on train only,
        {name: σ̂ = validation RMSE of the train-only model [K]}), each keyed by candidate name.
    """
    train, val = _solved(df, split["train"]), _solved(df, split["val"])
    both = np.concatenate([train, val])
    T_j_C = df["T_j_max"].to_numpy(float)
    alphas = tune_alphas(features.iloc[train], df.iloc[train], features.iloc[val], df.iloc[val],
                         scfg["alphas"], ["T_j_max"])
    ridges = [RidgeSurrogate(alphas).fit(features.iloc[rows], df.iloc[rows])
              for rows in (both, train)]
    zero_d = partial(_base_0d, cfg=cfg, scfg=scfg)
    # (refit base, train-only base): the 0-D estimate has nothing to fit.
    bases = {"0d": (zero_d, zero_d),
             "ridge": tuple(partial(_base_ridge, ridge=r, cfg=cfg) for r in ridges)}
    residuals = {kind: [T_j_C - base(df) for base in pair] for kind, pair in bases.items()}
    X = features[list(T_J_FEATURES)]
    fitted = Parallel(n_jobs=n_jobs)(
        delayed(_fit_one)(X, residuals[kind][1], train, val, constraints, False, scfg["gbm"],
                          scfg["seed"], y_refit=residuals[kind][0])
        for kind, constraints in CANDIDATES.values())
    models, probes = ({REFERENCE: HybridModel(bases["ridge"][i])}
                      | {name: HybridModel(bases[kind][i], pair[i]) for (name, (kind, _)), pair
                         in zip(CANDIDATES.items(), fitted, strict=True)}
                      for i in (0, 1))
    at_val = df.iloc[val]
    sigma_K = {name: _rmse(at_val["T_j_max"] - probe.predict_t_j(at_val))
               for name, probe in probes.items()}
    return models, probes, sigma_K


def t_j_report(predictors: dict[str, Callable], sigma_K: dict[str, float], truth: pd.DataFrame,
               cfg: dict, scfg: dict, bounds: dict) -> pd.DataFrame:
    """The same T_j_max report for every candidate (hybrid and MLP; D33).

    Args:
        predictors: {name: raw solver inputs to T_j_max [°C]}.
        sigma_K: {name: σ̂ used in the C1 rule [K]}.
        truth: stored-dataset rows to score [-].
        cfg: full config.
        scfg: ``config/surrogate.json``.
        bounds: ``config/sampling_bounds.json``.

    Returns:
        DataFrame ``model``, ``quantity``, ``metric``, ``value``: the errors [K], C1 counts and
        rates, σ̂ [K], and per swept input ``violation_rate``, ``wrong_step_share`` [-] and
        ``max_violation`` [K].
    """
    frames = []
    for name, predict in predictors.items():
        pred = pd.DataFrame({"T_j_max": predict(truth)}, index=truth.index)
        sweeps = monotonicity_sweeps(predict, bounds, seed=scfg["seed"], **scfg["sweeps"])
        long = sweeps.melt(id_vars="input", var_name="metric", value_name="value")
        sigma_row = pd.DataFrame({"quantity": ["T_j_max"], "metric": "sigma_K",
                                  "value": sigma_K[name]})
        frames += [f.assign(model=name) for f in
                   (evaluate_predictions(truth, pred, sigma_K[name], cfg, scfg), sigma_row,
                    long.assign(quantity="sweep_" + long.input).drop(columns="input"))]
    return pd.concat(frames, ignore_index=True)[["model", "quantity", "metric", "value"]]
