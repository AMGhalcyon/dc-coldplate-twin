"""Gradient-boosted surrogate (SPEC §10 model 2; decisions.md D32).

- T_j_max: ``HistGradientBoostingRegressor`` on the seven raw inputs it depends on (not T_amb,
  D26), monotone in +u, +T_fws_set, +R_tim and −V_fws_frac; s_tcs is free (D23). The same model
  without constraints is kept to show what the constraint costs.
- Seven other targets: unconstrained regressors on ``FEATURE_COLUMNS``.
- mode: a three-class classifier; P(chiller on) = 1 − P(free) is the hurdle gate.
- W_chiller: two hurdle variants. ``log``: one regressor on log(W) over chiller-on rows,
  W = P(on)·exp(ŷ) (no bias correction of the log transform). ``per_mode``: one regressor per
  mode on the trim duty Q_trim = W·COP, W = (P_partial·Q_partial + P_chiller·Q_chiller)/COP, with
  the COP in closed form (SPEC §5.6). ``config/surrogate.json`` names the variant in use.

Tree outputs are piecewise constant, so no form here is smooth.

Validation rows pick the leaf count and the tree count and give σ̂; the model is then refit on
train + validation. Test rows are never read here (CLAUDE.md rule 8).
"""

import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import log_loss, mean_pinball_loss

from dcct.physics.chiller import chiller
from dcct.surrogate.evaluate import evaluate_predictions, mode_accuracy
from dcct.surrogate.features import FEATURE_COLUMNS, INPUT_COLUMNS, build_features
from dcct.surrogate.models import predict_all
from dcct.surrogate.train import _rmse, _solved

T_J_FEATURES = tuple(c for c in INPUT_COLUMNS if c != "T_amb")
MONOTONE = {"u": 1, "T_fws_set": 1, "R_tim_Kcm2W": 1, "V_fws_frac": -1}
MODES = ("free", "partial", "chiller")
VARIANTS = ("log", "per_mode")
CHILLER_FORMS = tuple(f"{v}_{gate}" for v in VARIANTS for gate in ("expected", "gate"))
SWEEP_TOL = 1e-9  # a step against the sign smaller than this is round-off


def chiller_cop(T_fws_set_C: np.ndarray, T_amb_C: np.ndarray, cfg: dict) -> np.ndarray:
    """Chiller COP per row, from ``physics.chiller`` so the lift clip is not duplicated (§5.6).

    Args:
        T_fws_set_C: FWS supply set point [°C].
        T_amb_C: outdoor air [°C].
        cfg: full config (``chiller``).

    Returns:
        COP [-].
    """
    return np.array([chiller(0.0, float(t_set), float(t_amb), cfg)["COP"]
                     for t_set, t_amb in zip(T_fws_set_C, T_amb_C, strict=True)])


def chiller_power_log(p_on: np.ndarray, log_W: np.ndarray, *, hard: bool) -> np.ndarray:
    """W_chiller of the log variant: P(on)·exp(ŷ), or exp(ŷ) where P(on) > 0.5 (D32).

    Args:
        p_on: predicted probability that the chiller runs [-].
        log_W: predicted log of the chiller power on chiller-on rows [log W].
        hard: use the hard gate instead of the expected value.

    Returns:
        W_chiller [W].
    """
    gate = (p_on > 0.5) if hard else p_on
    return gate * np.exp(log_W)


def chiller_power_per_mode(proba: pd.DataFrame, Q_partial_W: np.ndarray, Q_chiller_W: np.ndarray,
                           COP: np.ndarray, *, hard: bool) -> np.ndarray:
    """W_chiller of the per-mode variant (D32).

    Args:
        proba: mode probabilities, columns ``MODES`` [-].
        Q_partial_W: predicted trim duty if the mode is ``partial`` [W]; clipped at >= 0.
        Q_chiller_W: predicted trim duty if the mode is ``chiller`` [W]; clipped at >= 0.
        COP: ``chiller_cop`` of the same rows [-].
        hard: take the most likely mode instead of the expected value.

    Returns:
        W_chiller [W].
    """
    p = proba[list(MODES)].to_numpy(float)
    Q_W = np.column_stack([np.zeros(len(p)), np.clip(Q_partial_W, 0, None),
                           np.clip(Q_chiller_W, 0, None)])
    if hard:
        p = np.eye(len(MODES))[p.argmax(axis=1)]
    return (p * Q_W).sum(axis=1) / COP


class GbmSurrogate:
    """The fitted estimators; ``predict`` has the columns of ``RidgeSurrogate.predict``."""

    def __init__(self, estimators: dict, targets: list[str], variant: str, cfg: dict):
        """Args: estimators by name (the targets, ``T_j_max_free``, ``mode``, ``log_W``,
        ``Q_partial``, ``Q_chiller``); targets and chiller variant of the config; full config."""
        self.estimators = dict(estimators)
        self.targets = tuple(targets)
        self.variant = variant
        self.cfg = cfg

    def _run(self, name: str, features: pd.DataFrame) -> np.ndarray:
        columns = T_J_FEATURES if name.startswith("T_j_max") else FEATURE_COLUMNS
        return self.estimators[name].predict(features[list(columns)])

    def predict_t_j(self, features: pd.DataFrame) -> np.ndarray:
        """Monotone T_j_max [°C]."""
        return self._run("T_j_max", features)

    def predict_t_j_free(self, features: pd.DataFrame) -> np.ndarray:
        """Unconstrained T_j_max [°C]."""
        return self._run("T_j_max_free", features)

    def mode_proba(self, features: pd.DataFrame) -> pd.DataFrame:
        """Probability of each of ``MODES`` [-]; 0 for a mode absent from the training rows."""
        clf = self.estimators["mode"]
        proba = clf.predict_proba(features[list(FEATURE_COLUMNS)])
        return pd.DataFrame(proba, columns=clf.classes_, index=features.index).reindex(
            columns=list(MODES), fill_value=0.0)

    def predict_mode(self, features: pd.DataFrame) -> np.ndarray:
        """Most likely mode."""
        return self.estimators["mode"].predict(features[list(FEATURE_COLUMNS)])

    def chiller_forms(self, features: pd.DataFrame) -> dict[str, np.ndarray]:
        """W_chiller [W] in all four forms, keys ``CHILLER_FORMS``."""
        proba = self.mode_proba(features)
        p_on, log_W = 1.0 - proba["free"].to_numpy(), self._run("log_W", features)
        COP = chiller_cop(features["T_fws_set"], features["T_amb"], self.cfg)
        Q = self._run("Q_partial", features), self._run("Q_chiller", features)
        return {"log_expected": chiller_power_log(p_on, log_W, hard=False),
                "log_gate": chiller_power_log(p_on, log_W, hard=True),
                "per_mode_expected": chiller_power_per_mode(proba, *Q, COP, hard=False),
                "per_mode_gate": chiller_power_per_mode(proba, *Q, COP, hard=True)}

    def predict(self, features: pd.DataFrame) -> pd.DataFrame:
        """All learned targets, same index as ``features``; W_chiller is the expected value of the
        configured variant."""
        columns = {t: self._run(t, features) for t in self.targets if t != "W_chiller_W"}
        columns["W_chiller_W"] = self.chiller_forms(features)[f"{self.variant}_expected"]
        return pd.DataFrame(columns, index=features.index)[list(self.targets)]


def _fit_one(X: pd.DataFrame, y: np.ndarray, train: np.ndarray, val: np.ndarray,
             constraints: dict | None, classify: bool, gbm: dict, seed: int,
             y_refit: np.ndarray | None = None, quantile: float | None = None):
    """Choose leaves and tree count on the validation rows; fit on train and on train + val.

    ``y_refit`` is the target of the refit where it differs from ``y``: the residual on a base
    model that is itself refit (D33). ``quantile`` [-] fits that quantile of ``y`` instead of its
    mean, with the pinball loss for early stopping and the leaf choice (D34).

    Returns:
        (estimator refit on train + validation, estimator fitted on train only).
    """
    if not len(train) or not len(val):
        raise ValueError(f"_fit_one: {len(train)} train and {len(val)} validation rows")
    cls = HistGradientBoostingClassifier if classify else HistGradientBoostingRegressor
    common = {"learning_rate": gbm["learning_rate"], "random_state": seed}
    if constraints is not None:
        common["monotonic_cst"] = constraints
    if quantile is not None:
        common |= {"loss": "quantile", "quantile": quantile}
    best = None
    for leaves in gbm["max_leaf_nodes"]:
        probe = cls(max_leaf_nodes=leaves, max_iter=gbm["max_iter"], early_stopping=True,
                    n_iter_no_change=gbm["n_iter_no_change"], **common)
        probe.fit(X.iloc[train], y[train], X_val=X.iloc[val], y_val=y[val])
        if classify:
            score = log_loss(y[val], probe.predict_proba(X.iloc[val]), labels=probe.classes_)
        elif quantile is not None:
            score = mean_pinball_loss(y[val], probe.predict(X.iloc[val]), alpha=quantile)
        else:
            score = _rmse(pd.Series(probe.predict(X.iloc[val]) - y[val]))
        if best is None or score < best[0]:
            best = score, leaves, probe
    _, leaves, probe = best
    both = np.concatenate([train, val])
    refit = cls(max_leaf_nodes=leaves, max_iter=probe.n_iter_, early_stopping=False, **common)
    return refit.fit(X.iloc[both], (y if y_refit is None else y_refit)[both]), probe


def fit_gbm(features: pd.DataFrame, df: pd.DataFrame, split: dict[str, np.ndarray], cfg: dict,
            scfg: dict, n_jobs: int = 1) -> tuple[GbmSurrogate, GbmSurrogate, dict[str, float]]:
    """Fit every estimator on one split (solved rows only; D32).

    Args:
        features: ``build_features(df)``, every row [-].
        df: stored dataset rows (``status``, ``mode`` and the targets) [-].
        split: one entry of ``make_splits``; only ``train`` and ``val`` are read.
        cfg: full config.
        scfg: ``config/surrogate.json`` (``gbm``, ``targets``, ``chiller_variant``, ``seed``).
        n_jobs: estimators fitted at once [-]; -1 uses every core.

    Returns:
        (model refit on train + validation, model fitted on train only,
        {"gbm", "gbm_free": σ̂ = validation RMSE of T_j_max of the train-only model [K]}).
    """
    train, val = _solved(df, split["train"]), _solved(df, split["val"])
    mode = df["mode"].to_numpy()
    W_W = df["W_chiller_W"].to_numpy(float)
    on = W_W > 0
    Q_trim_W = W_W * chiller_cop(df["T_fws_set"], df["T_amb"], cfg)
    X_t_j, X = features[list(T_J_FEATURES)], features[list(FEATURE_COLUMNS)]
    T_j = df["T_j_max"].to_numpy(float)

    specs = {"T_j_max": (X_t_j, T_j, train, val, MONOTONE, False),
             "T_j_max_free": (X_t_j, T_j, train, val, None, False),
             "mode": (X, mode, train, val, None, True),
             "log_W": (X, np.log(np.where(on, W_W, 1.0)), train[on[train]], val[on[val]], None,
                       False)}
    specs |= {f"Q_{m}": (X, Q_trim_W, train[mode[train] == m], val[mode[val] == m], None, False)
              for m in ("partial", "chiller")}
    specs |= {t: (X, df[t].to_numpy(float), train, val, None, False)
              for t in scfg["targets"] if t not in ("T_j_max", "W_chiller_W")}
    fitted = Parallel(n_jobs=n_jobs)(delayed(_fit_one)(*spec, scfg["gbm"], scfg["seed"])
                                     for spec in specs.values())
    model, probe = (GbmSurrogate({name: pair[i] for name, pair in zip(specs, fitted, strict=True)},
                                 scfg["targets"], scfg["chiller_variant"], cfg) for i in (0, 1))
    at_val = features.iloc[val]
    sigma = {"gbm": _rmse(pd.Series(probe.predict_t_j(at_val) - T_j[val])),
             "gbm_free": _rmse(pd.Series(probe.predict_t_j_free(at_val) - T_j[val]))}
    return model, probe, sigma


def evaluate_gbm(model: GbmSurrogate, sigma_K: dict[str, float], truth: pd.DataFrame, cfg: dict,
                 scfg: dict) -> pd.DataFrame:
    """Metrics of one set of rows: both T_j models, the four chiller forms and the mode accuracy.

    Args:
        model: fitted ``GbmSurrogate``.
        sigma_K: {"gbm", "gbm_free": σ̂ of T_j_max [K]}.
        truth: stored-dataset rows to score [-].
        cfg: full config.
        scfg: ``config/surrogate.json``.

    Returns:
        DataFrame ``model``, ``quantity``, ``metric``, ``value``.
    """
    features = build_features(truth, cfg)
    free = pd.DataFrame({"T_j_max": model.predict_t_j_free(features)}, index=truth.index)
    preds = {"gbm": (predict_all(model, truth, cfg), sigma_K["gbm"]),
             "gbm_free": (free, sigma_K["gbm_free"])}
    for form, W_W in model.chiller_forms(features).items():
        preds[f"chiller_{form}"] = pd.DataFrame({"W_chiller_W": W_W}, index=truth.index), 0.0
    frames = [evaluate_predictions(truth, pred, sigma, cfg, scfg).assign(model=name)
              for name, (pred, sigma) in preds.items()]

    ok = (truth["status"] == "ok").to_numpy()
    p_on = 1.0 - model.mode_proba(features)["free"].to_numpy()
    accuracy = mode_accuracy(truth["mode"].to_numpy()[ok], model.predict_mode(features)[ok],
                             p_on[ok])
    extra = [("gbm", "mode", metric, value) for metric, value in accuracy.items()]
    extra += [(name, "T_j_max", "sigma_K", sigma_K[name]) for name in ("gbm", "gbm_free")]
    frames.append(pd.DataFrame(extra, columns=["model", "quantity", "metric", "value"]))
    return pd.concat(frames, ignore_index=True)[["model", "quantity", "metric", "value"]]


def monotonicity_sweeps(predict, bounds: dict, *, per_input: int, points: int,
                        seed: int) -> pd.DataFrame:
    """Random one-dimensional sweeps of each constrained input over the sampling box (SPEC §10).

    Args:
        predict: features (the raw ``INPUT_COLUMNS``) to T_j_max [°C].
        bounds: ``config/sampling_bounds.json``.
        per_input: random base points per input of ``MONOTONE`` [-].
        points: evenly spaced values of the swept input [-].
        seed: seed of the base points [-].

    Returns:
        DataFrame ``input``, ``n_sweeps``, ``violation_rate`` (share of sweeps with a step against
        the sign) [-], ``max_violation`` (largest such step, 0 if none) [K] and
        ``wrong_step_share`` (share of all steps against the sign) [-].
    """
    rng = np.random.default_rng([seed, 2])
    rows = []
    for name, sign in MONOTONE.items():
        base = {c: rng.uniform(bounds[c]["min"], bounds[c]["max"], per_input)
                for c in INPUT_COLUMNS if c != "gpus_in_series"}
        base["gpus_in_series"] = rng.choice(bounds["gpus_in_series"]["values"], per_input)
        grid = pd.DataFrame(base).astype(float)
        grid = grid.loc[grid.index.repeat(points)].reset_index(drop=True)
        grid[name] = np.tile(np.linspace(bounds[name]["min"], bounds[name]["max"], points),
                             per_input)
        steps = sign * np.diff(np.asarray(predict(grid)).reshape(per_input, points), axis=1)
        worst = steps.min(axis=1)
        rows.append((name, per_input, float((worst < -SWEEP_TOL).mean()),
                     float(max(-worst.min(), 0.0)), float((steps < -SWEEP_TOL).mean())))
    return pd.DataFrame(rows, columns=["input", "n_sweeps", "violation_rate", "max_violation",
                                       "wrong_step_share"])


def check_chiller_variant(validation: pd.DataFrame, scfg: dict) -> None:
    """Refuse a configured variant that is not the better one on the validation rows (D32).

    Args:
        validation: ``evaluate_gbm`` of the train-only model on the random split's validation rows.
        scfg: ``config/surrogate.json`` (``chiller_variant``).

    Raises:
        ValueError: the other variant has the lower expected-value WAPE.
    """
    wape = validation[(validation.quantity == "W_chiller_W") & (validation.metric == "WAPE")]
    wape = wape.set_index("model").value
    best = min(VARIANTS, key=lambda v: wape[f"chiller_{v}_expected"])
    if scfg["chiller_variant"] != best:
        raise ValueError(f"chiller_variant is {scfg['chiller_variant']!r}, but {best!r} has the "
                         "lower validation WAPE; set it in config/surrogate.json")
