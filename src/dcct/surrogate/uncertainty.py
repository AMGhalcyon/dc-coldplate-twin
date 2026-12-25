"""Per-point uncertainty of T_j_max and its calibration (SPEC §10 model 5; decisions.md D34).

Every method gives a prediction and a σ per row, so they share one form: the two-sided interval is
prediction ± z·k·σ and the upper bound of the C1 rule is prediction + z·k·σ, with k = 1 for the raw
method and k a split-conformal factor after recalibration.

- deep ensemble: mean and standard deviation (ddof 1) of ``mlp.fit_ensemble``;
- quantile GBM: the 5 % and 95 % quantiles of (truth − ridge), sorted where they cross; the
  prediction is their midpoint and σ is half their distance over z, so k scales the half-width
  around the midpoint and k = 1 gives the quantiles back.

The intervals cover surrogate error against the solver only, not the error of the physics model
or of hardware. No torch here: an ensemble member is anything with ``predict_t_j``.
"""

import math

import numpy as np
import pandas as pd
from scipy.stats import binomtest
from sklearn.neighbors import NearestNeighbors

from dcct.surrogate.evaluate import false_safe
from dcct.surrogate.features import build_features
from dcct.surrogate.gbm import T_J_FEATURES, _fit_one
from dcct.surrogate.models import RidgeSurrogate, tune_alphas
from dcct.surrogate.train import _solved

SIDES = ("two", "up")


def conformal_quantile(scores: np.ndarray, level: float) -> float:
    """The ⌈(n+1)·level⌉-th smallest score, the split-conformal quantile.

    Args:
        scores: calibration scores [-].
        level: target coverage in (0, 1) [-].

    Raises:
        ValueError: too few scores for the level.
    """
    n = len(scores)
    rank = math.ceil((n + 1) * level - 1e-9)  # 1e-9: (n+1)·level may land just above an integer
    if rank > n:
        raise ValueError(f"conformal_quantile: {n} rows are too few for level {level}")
    return float(np.sort(scores)[rank - 1])


def _scores(truth: np.ndarray, pred: np.ndarray, sigma: np.ndarray,
            z: float) -> dict[str, np.ndarray]:
    """|error| and signed error (truth − prediction), each over z·σ."""
    truth, pred, sigma = (np.asarray(a, float) for a in (truth, pred, sigma))
    if not (np.isfinite(sigma).all() and (sigma > 0).all()):
        raise ValueError("sigma must be finite and positive on every row")
    signed = (truth - pred) / (z * sigma)
    return {"two": np.abs(signed), "up": signed}


def calibration_factors(truth: np.ndarray, pred: np.ndarray, sigma: np.ndarray, *, z: float,
                        coverage: float) -> dict[str, float]:
    """The two factors on σ that give the wanted coverage on these rows.

    Args:
        truth: solver T_j_max [°C].
        pred: predicted T_j_max [°C].
        sigma: per-row σ [K].
        z: one-sided margin multiplier (1.645) [-].
        coverage: two-sided level; the upper level is (1 + coverage) / 2 [-].

    Returns:
        ``two`` (|error| <= z·k·σ) and ``up`` (truth <= prediction + z·k·σ) [-].
    """
    scores = _scores(truth, pred, sigma, z)
    levels = {"two": coverage, "up": (1 + coverage) / 2}
    return {side: conformal_quantile(scores[side], levels[side]) for side in SIDES}


def cross_calibrate(truth: np.ndarray, pred: np.ndarray, sigma: np.ndarray, *, seed: int,
                    z: float, coverage: float) -> tuple[dict, dict, np.ndarray]:
    """Factors fitted on one random half of the rows and applied to the other, both ways.

    Args:
        truth, pred, sigma, z, coverage: as ``calibration_factors``.
        seed: seed of the halving [-].

    Returns:
        ({side: factor per row, fitted on the half the row is not in},
        {"fit_A", "fit_B", "all": factors fitted on those rows},
        True where the row is in half A).
    """
    truth, pred, sigma = (np.asarray(a, float) for a in (truth, pred, sigma))
    n = len(truth)
    half_a = np.zeros(n, bool)
    half_a[np.random.default_rng([seed, 3]).permutation(n)[:n // 2]] = True
    factors = {name: calibration_factors(truth[rows], pred[rows], sigma[rows], z=z,
                                         coverage=coverage)
               for name, rows in (("fit_A", half_a), ("fit_B", ~half_a),
                                  ("all", np.ones(n, bool)))}
    per_row = {side: np.where(half_a, factors["fit_B"][side], factors["fit_A"][side])
               for side in SIDES}
    return per_row, factors, half_a


def covered(truth: np.ndarray, pred: np.ndarray, sigma: np.ndarray, k_two, k_up, *,
            z: float) -> dict[str, np.ndarray]:
    """Per row, True where the interval (``two``) and the upper bound (``up``) hold the truth.

    Args: as ``interval_report``; ``truth`` is the solver T_j_max [°C].
    """
    scores = _scores(truth, pred, sigma, z)
    return {"two": scores["two"] <= k_two, "up": scores["up"] <= k_up}


def mcnemar_exact(a: np.ndarray, b: np.ndarray) -> tuple[int, int, float]:
    """Exact McNemar test of two methods' hits on the same rows.

    Args:
        a, b: True where the method covers the row [-].

    Returns:
        (rows only ``a`` covers, rows only ``b`` covers, two-sided p of an even split of those);
        p is 1 when no row differs.
    """
    a, b = np.asarray(a, bool), np.asarray(b, bool)
    only_a, only_b = int((a & ~b).sum()), int((b & ~a).sum())
    n = only_a + only_b
    return only_a, only_b, float(binomtest(only_a, n, 0.5).pvalue) if n else 1.0


def interval_report(truth: pd.DataFrame, pred: np.ndarray, sigma: np.ndarray, k_two, k_up,
                    cfg: dict, scfg: dict) -> pd.DataFrame:
    """Coverage, width and C1 false-safe counts of one method on one set of rows.

    Args:
        truth: solved stored-dataset rows (``T_j_max``, ``C1``) [-].
        pred: predicted T_j_max [°C].
        sigma: per-row σ [K].
        k_two, k_up: factors, one number or one per row [-].
        cfg: full config (``T_j_lim_C``).
        scfg: ``config/surrogate.json`` (``z``, ``boundary_band_K``, ``uq``).

    Returns:
        DataFrame ``quantity``, ``metric``, ``value``. ``interval``: per subset (``all``, ``band``
        within ±band of the limit, ``hot`` above ``uq.hot_above_C``; by the true T_j_max) the row
        count, two-sided and upper coverage and mean two-sided width [K]. ``C1``: ``false_safe``
        with the upper bound, D31's definitions.
    """
    z, lim = scfg["z"], cfg["T_j_lim_C"]
    t = truth["T_j_max"].to_numpy(float)
    two, up = covered(t, pred, sigma, k_two, k_up, z=z).values()
    width = 2 * z * np.asarray(k_two) * np.asarray(sigma, float)
    subsets = {"all": np.ones(len(t), bool), "band": np.abs(t - lim) <= scfg["boundary_band_K"],
               "hot": t > scfg["uq"]["hot_above_C"]}
    rows = []
    for name, mask in subsets.items():
        values = {"n_rows": float(mask.sum())}
        if mask.any():
            values |= {"coverage_two": float(two[mask].mean()),
                       "coverage_up": float(up[mask].mean()),
                       "mean_width_K": float(width[mask].mean())}
        rows += [("interval", f"{name}_{metric}", value) for metric, value in values.items()]
    upper = np.asarray(pred, float) + z * np.asarray(k_up) * np.asarray(sigma, float)
    counts = false_safe(truth["C1"], t, upper, sigma_K=0.0, z=z, T_j_lim_C=lim,
                        band_K=scfg["boundary_band_K"])
    rows += [("C1", metric, value) for metric, value in counts.items()]
    return pd.DataFrame(rows, columns=["quantity", "metric", "value"])


def limit_report(truth: pd.DataFrame, pred: np.ndarray, sigma: np.ndarray, k_two, k_up,
                 cfg: dict, scfg: dict) -> dict[str, float]:
    """``interval_report`` of independent points near the limit, with 95 % binomial intervals.

    Args: as ``interval_report``; every row counts, whatever its T_j_max.

    Returns:
        ``n_rows``; ``coverage_two`` and ``coverage_up`` with exact two-sided ``_low``/``_high``;
        ``mean_width_K``; ``n_unsafe``, ``n_pred_safe``, ``n_false_safe``, ``false_safe_rate``
        (of predicted safe) and its exact one-sided ``false_safe_rate_upper95``; ``n_safe``,
        ``n_safe_rejected`` (C1 met, but the upper bound is above the limit) and
        ``safe_rejected_share``.
    """
    report = interval_report(truth, pred, sigma, k_two, k_up, cfg, scfg)
    value = report.set_index(["quantity", "metric"]).value
    n = int(value["interval", "all_n_rows"])
    out = {"n_rows": n}
    for side in SIDES:
        share = value["interval", f"all_coverage_{side}"]
        ci = binomtest(round(share * n), n).proportion_ci(method="exact")
        out |= {f"coverage_{side}": share, f"coverage_{side}_low": ci.low,
                f"coverage_{side}_high": ci.high}
    safe = int(value["C1", "n_pred_safe"])
    false = int(value["C1", "n_false_safe"])
    unsafe = int(value["C1", "n_unsafe"])
    upper95 = (binomtest(false, safe, alternative="less").proportion_ci(method="exact").high
               if safe else math.nan)
    rejected = (n - unsafe) - (safe - false)
    return out | {"mean_width_K": value["interval", "all_mean_width_K"], "n_unsafe": unsafe,
                  "n_pred_safe": safe, "n_false_safe": false,
                  "false_safe_rate": false / safe if safe else math.nan,
                  "false_safe_rate_upper95": upper95, "n_safe": n - unsafe,
                  "n_safe_rejected": rejected,
                  "safe_rejected_share": rejected / (n - unsafe) if n > unsafe else math.nan}


def interval_score(truth: np.ndarray, lower: np.ndarray, upper: np.ndarray,
                   alpha: float) -> np.ndarray:
    """Negatively oriented interval score of central (1 − α) intervals, per row [K].

    (u − l) + (2/α)·(l − x) if x < l + (2/α)·(x − u) if x > u (Gneiting and Raftery 2007, eq. 43);
    lower is better.

    Args:
        truth: x, solver T_j_max [°C].
        lower, upper: interval ends [°C].
        alpha: 1 minus the nominal coverage [-].
    """
    outside = np.maximum(lower - truth, 0.0) + np.maximum(truth - upper, 0.0)
    return (upper - lower) + (2 / alpha) * outside


def paired_bootstrap_ci(diff: np.ndarray, *, seed: int, n_resamples: int,
                        level: float = 0.95) -> tuple[float, float, float]:
    """Mean of paired differences and its percentile bootstrap interval, resampling rows.

    Args:
        diff: one score difference per scored point [unit of the score].
        seed: of the resampling [-].
        n_resamples: resamples [-].
        level: coverage of the interval [-].

    Returns:
        (mean, low, high) [unit of the score].
    """
    diff = np.asarray(diff, float)
    rng = np.random.default_rng(seed)
    means = np.array([diff[rng.integers(0, len(diff), len(diff))].mean()
                      for _ in range(n_resamples)])
    low, high = np.quantile(means, [(1 - level) / 2, (1 + level) / 2])
    return float(diff.mean()), float(low), float(high)


def ensemble_predict(members: list, inputs: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Mean [°C] and standard deviation (ddof 1) [K] of the members' T_j_max."""
    each = np.stack([member.predict_t_j(inputs) for member in members])
    return each.mean(axis=0), each.std(axis=0, ddof=1)


class QuantileGbm:
    """Ridge T_j_max plus two quantile regressors on (truth − ridge) (D34)."""

    def __init__(self, ridge: RidgeSurrogate, lower, upper, cfg: dict, z: float):
        """Args: the train-row ridge; the two fitted regressors; full config; z [-]."""
        self.ridge, self.lower, self.upper, self.cfg, self.z = ridge, lower, upper, cfg, z

    def _raw(self, inputs: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        base = self.ridge.predict(build_features(inputs, self.cfg))["T_j_max"].to_numpy()
        X = inputs[list(T_J_FEATURES)]
        return base + self.lower.predict(X), base + self.upper.predict(X)

    def bounds(self, inputs: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """Lower and upper quantile of T_j_max [°C], sorted where they cross."""
        low, high = self._raw(inputs)
        return np.minimum(low, high), np.maximum(low, high)

    def predict(self, inputs: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(midpoint [°C], σ = half-width / z [K], True where the two quantiles crossed)."""
        low, high = self._raw(inputs)
        return (low + high) / 2, np.abs(high - low) / (2 * self.z), low > high


def fit_quantile_gbm(features: pd.DataFrame, df: pd.DataFrame, split: dict[str, np.ndarray],
                     cfg: dict, scfg: dict) -> QuantileGbm:
    """Fit the quantile GBM on one split's train rows (solved rows only).

    The ridge sees train rows only; the validation rows choose its alpha and, by the pinball loss,
    each regressor's leaf and tree count.

    Args:
        features: ``build_features(df)``, every row [-].
        df: stored dataset rows [-].
        split: only ``train`` and ``val`` are read.
        cfg: full config.
        scfg: ``config/surrogate.json`` (``gbm``, ``alphas``, ``uq``, ``z``, ``seed``).
    """
    train, val = _solved(df, split["train"]), _solved(df, split["val"])
    alphas = tune_alphas(features.iloc[train], df.iloc[train], features.iloc[val], df.iloc[val],
                         scfg["alphas"], ["T_j_max"])
    ridge = RidgeSurrogate(alphas).fit(features.iloc[train], df.iloc[train])
    residual = df["T_j_max"].to_numpy(float) - ridge.predict(features)["T_j_max"].to_numpy()
    X = features[list(T_J_FEATURES)]
    tail = (1 - scfg["uq"]["coverage"]) / 2
    lower, upper = (_fit_one(X, residual, train, val, None, False, scfg["gbm"], scfg["seed"],
                             quantile=q)[1]  # the train-only fit
                    for q in (round(tail, 6), round(1 - tail, 6)))
    return QuantileGbm(ridge, lower, upper, cfg, scfg["z"])


def train_distance(train: pd.DataFrame, inputs: pd.DataFrame) -> np.ndarray:
    """Euclidean distance to the nearest train row in the seven raw T_j inputs [-] (SPEC §10).

    Args:
        train: train rows; their mean and standard deviation scale every column.
        inputs: rows to measure.
    """
    X = train[list(T_J_FEATURES)].to_numpy(float)
    mean, std = X.mean(axis=0), X.std(axis=0)
    std = np.where(std > 0, std, 1.0)
    nearest = NearestNeighbors(n_neighbors=1).fit((X - mean) / std)
    scaled = (inputs[list(T_J_FEATURES)].to_numpy(float) - mean) / std
    return nearest.kneighbors(scaled)[0][:, 0]
