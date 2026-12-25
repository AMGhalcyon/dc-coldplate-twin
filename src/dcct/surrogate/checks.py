"""Physics-consistency checks and Shapley values of the candidate surrogate (SPEC §10; D35, D37).

No final surrogate is chosen. The candidate system checked here is

- T_j_max: mean of the five ``ridge_mlp_no_amb`` ensemble members, whose ridge base does not see
  T_amb (D36, D37);
- W_chiller: the ``per_mode`` hurdle of the gradient-boosted surrogate (D32);
- W_pump_fws: closed form (D31);
- every other learned target: ``mlp_multi`` (D33),

all fitted on one split's train rows, with validation rows for early stopping and no refit.
Only ``fit_candidate`` needs torch and only ``shap_values`` needs shap, so both import them
inside.

``shap_values`` and ``shapley_brute_force`` answer the same question, the interventional Shapley
value with independent masking: the inputs outside a coalition are taken from background rows,
independently of those inside. That fits these inputs, which were sampled independently (D25).
"""

from collections.abc import Callable
from dataclasses import dataclass
from math import factorial

import numpy as np
import pandas as pd

from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.props import enthalpy, enthalpy_inv, props
from dcct.surrogate.features import FEATURE_COLUMNS, INPUT_COLUMNS, build_features
from dcct.surrogate.gbm import GbmSurrogate, chiller_cop, chiller_power_per_mode, fit_gbm
from dcct.surrogate.models import PARTS_OF_P_TOTAL, w_pump_fws_W
from dcct.surrogate.uncertainty import ensemble_predict

OUTPUTS = ("T_j_max", "P_total_W")  # the two quantities SPEC §10 asks SHAP for


@dataclass(frozen=True)
class Candidate:
    """The fitted parts of the candidate system (see the module docstring)."""

    members: list  # ridge_mlp_no_amb models of the ensemble
    multi: object  # mlp_multi
    hurdle: GbmSurrogate
    cfg: dict


def fit_candidate(features: pd.DataFrame, df: pd.DataFrame, split: dict[str, np.ndarray],
                  cfg: dict, scfg: dict, n_jobs: int = 1) -> Candidate:
    """Fit the candidate system on one split's train rows (solved rows only). Needs torch.

    Args:
        features: ``build_features(df)``, every row [-].
        df: stored dataset rows [-].
        split: only ``train`` and ``val`` are read.
        cfg: full config.
        scfg: ``config/surrogate.json``; ``chiller_variant`` must be ``per_mode``.
        n_jobs: fits run at once [-]; -1 uses every core.
    """
    from dcct.surrogate.mlp import fit_ensemble, fit_mlp

    if scfg["chiller_variant"] != "per_mode":
        raise ValueError(f"fit_candidate: the candidate uses the per_mode chiller, the config "
                         f"says {scfg['chiller_variant']!r}")
    members = fit_ensemble(features, df, split, cfg, scfg, n_jobs=n_jobs, name="ridge_mlp_no_amb")
    multi = fit_mlp(features, df, split, cfg, scfg, names=("mlp_multi",))[0]["mlp_multi"]
    hurdle = fit_gbm(features, df, split, cfg, scfg, n_jobs=n_jobs)[1]  # train rows only
    return Candidate(members, multi, hurdle, cfg)


def chiller_power_W(hurdle: GbmSurrogate, inputs: pd.DataFrame) -> np.ndarray:
    """The ``per_mode`` expected W_chiller [W], each COP evaluated once.

    Same values as ``hurdle.chiller_forms(...)["per_mode_expected"]``, which calls the chiller
    model row by row; Shapley values repeat the same (T_fws_set, T_amb) pairs many times.

    Args:
        hurdle: fitted ``GbmSurrogate``.
        inputs: ``INPUT_COLUMNS`` [units as in ``solve_rack``].
    """
    features = build_features(inputs, hurdle.cfg)
    pairs, inverse = np.unique(features[["T_fws_set", "T_amb"]].to_numpy(), axis=0,
                               return_inverse=True)
    COP = chiller_cop(pairs[:, 0], pairs[:, 1], hurdle.cfg)[inverse.ravel()]
    X = features[list(FEATURE_COLUMNS)]
    return chiller_power_per_mode(hurdle.mode_proba(features),
                                  hurdle.estimators["Q_partial"].predict(X),
                                  hurdle.estimators["Q_chiller"].predict(X), COP, hard=False)


def t_j_max_C(members: list, inputs: pd.DataFrame) -> np.ndarray:
    """The ensemble mean T_j_max [°C], each distinct row of what the members see evaluated once.

    The members see every input but T_amb. A float32 network returns values that differ by about
    1e-8 K with a row's place in the batch, so without this, rows that differ in T_amb alone would
    not get exactly the same T_j_max and T_amb would get a Shapley value of about 1e-10 K, not 0.
    Rows that are all distinct are evaluated as ``ensemble_predict`` would.

    Args:
        members: ``ridge_mlp_no_amb`` models.
        inputs: ``INPUT_COLUMNS`` [units as in ``solve_rack``].
    """
    seen = inputs[[c for c in INPUT_COLUMNS if c != "T_amb"]].to_numpy(float)
    _, first, inverse = np.unique(seen, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(first)  # keep the rows' own order, so distinct rows are unchanged
    mean = ensemble_predict(members, inputs.iloc[first[order]])[0]
    return mean[np.argsort(order)][inverse.ravel()]


def predict_candidate(model: Candidate, inputs: pd.DataFrame) -> pd.DataFrame:
    """Every output of the candidate system from the raw solver inputs.

    Args:
        model: ``fit_candidate`` result.
        inputs: ``INPUT_COLUMNS`` [units as in ``solve_rack``]; other columns are ignored.

    Returns:
        DataFrame, same index: ``T_j_max``, ``T_tcs_sup``, ``T_tcs_ret`` [°C], ``P_IT_W``,
        ``W_pump_tcs_W``, ``W_pump_fws_W``, ``W_fan_W``, ``W_chiller_W``, ``P_total_W`` [W]
        (SPEC §5.7), ``V_tcs_lpm`` [L/min] and ``Re_max`` [-].
    """
    X = inputs.loc[:, list(INPUT_COLUMNS)].astype(float)
    pred = model.multi.predict(X)
    pred["T_j_max"] = t_j_max_C(model.members, X)
    pred["W_chiller_W"] = chiller_power_W(model.hurdle, X)
    pred["W_pump_fws_W"] = w_pump_fws_W(X["V_fws_frac"].to_numpy(), model.cfg)
    pred["P_total_W"] = pred[list(PARTS_OF_P_TOTAL)].sum(axis=1)
    return pred


def t_j_and_p_total(model: Candidate, inputs: pd.DataFrame) -> np.ndarray:
    """``OUTPUTS`` of the candidate, shape (rows, 2): T_j_max [°C] and P_total [W]."""
    return predict_candidate(model, inputs)[list(OUTPUTS)].to_numpy()


def energy_residual(pred: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """How far predicted outputs are from the coolant energy balance (SPEC §10, §5.3).

    The IT heat warms the TCS flow from supply to return: h(T_tcs_ret) = h(T_tcs_sup) + P_IT/ṁ,
    with ṁ = ρ(T_tcs_sup)·V̇_tcs, the flow being measured at the supply (decisions.md D20). This is
    the solver's own balance, so solver rows give zero to round-off.

    Args:
        pred: ``T_tcs_sup``, ``T_tcs_ret`` [°C], ``V_tcs_lpm`` [L/min], ``P_IT_W`` [W].
        cfg: full config (``hydraulics.tcs_fluid``).

    Returns:
        DataFrame, same index: ``residual_K`` = T_tcs_ret minus the return temperature the other
        three imply [K]; ``residual_share`` = (ṁ·Δh − P_IT)/P_IT [-].

    Raises:
        PropertyRangeError: a temperature outside the property table.
    """
    fluid = cfg["hydraulics"]["tcs_fluid"]
    rows = []
    for row in pred[["T_tcs_sup", "T_tcs_ret", "V_tcs_lpm", "P_IT_W"]].itertuples(index=False):
        m_kgs = props(fluid, row.T_tcs_sup)["rho"] * lpm_to_m3s(row.V_tcs_lpm)
        h_sup = enthalpy(fluid, row.T_tcs_sup)
        implied_C = enthalpy_inv(fluid, h_sup + row.P_IT_W / m_kgs)
        carried_W = m_kgs * (enthalpy(fluid, row.T_tcs_ret) - h_sup)
        rows.append((row.T_tcs_ret - implied_C, (carried_W - row.P_IT_W) / row.P_IT_W))
    return pd.DataFrame(rows, columns=["residual_K", "residual_share"], index=pred.index)


def shapley_brute_force(predict: Callable, rows: pd.DataFrame,
                        background: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Exact Shapley values by evaluating every coalition of inputs (2ⁿ of them).

    φ_i = Σ_{S without i} |S|!·(n−|S|−1)!/n! · (v(S ∪ i) − v(S)), with v(S) the mean prediction
    over the background rows after the inputs in S are set to the explained row's values.

    Args:
        predict: DataFrame with the columns of ``rows`` to an array (rows, outputs).
        rows: rows to explain, one column per input (at most about 12).
        background: reference rows with the same columns.

    Returns:
        (values, shape (rows, inputs, outputs); base value per output, the mean prediction over
        the background) [unit of each output]. A NaN prediction makes that row's values NaN.
    """
    columns = list(rows.columns)
    n = len(columns)
    masks = ((np.arange(2**n)[:, None] >> np.arange(n)) & 1).astype(bool)  # bit i: input i is in S
    sizes = masks.sum(axis=1)
    weight = np.array([factorial(s) * factorial(n - s - 1) for s in range(n)]) / factorial(n)
    reference = background[columns].to_numpy(float)
    values = []
    for x in rows[columns].to_numpy(float):
        table = np.where(masks[:, None, :], x, reference[None, :, :]).reshape(-1, n)
        out = np.asarray(predict(pd.DataFrame(table, columns=columns)), float)
        v = out.reshape(2**n, len(reference), -1).mean(axis=1)
        without = [np.flatnonzero(~masks[:, i]) for i in range(n)]
        values.append(np.stack([weight[sizes[s]] @ (v[s + 2**i] - v[s])
                                for i, s in enumerate(without)]))
    base = np.asarray(predict(background[columns]), float).reshape(len(reference), -1).mean(axis=0)
    return np.stack(values), base


def shap_values(predict: Callable, rows: pd.DataFrame,
                background: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """``shapley_brute_force`` computed by ``shap.ExactExplainer``. Needs shap.

    The independent masker keeps every background row: its default would silently keep 100.
    """
    import shap

    columns = list(rows.columns)
    reference = background[columns].to_numpy(float)
    masker = shap.maskers.Independent(reference, max_samples=len(reference))
    explainer = shap.ExactExplainer(
        lambda x: np.asarray(predict(pd.DataFrame(x, columns=columns)), float), masker)
    explained = explainer(rows[columns].to_numpy(float))
    return explained.values, np.asarray(explained.base_values)[0]
