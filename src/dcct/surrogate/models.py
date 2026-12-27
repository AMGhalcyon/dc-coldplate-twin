"""Surrogate models: ridge on 2nd-order polynomial features, the closed-form FWS pump power and
model files (SPEC §10; decisions.md D31).

A saved model is a joblib file plus a JSON sidecar with the versions that wrote it and the file's
SHA-256. joblib files only load in the library versions that wrote them (and run arbitrary code on
load), so ``load_model`` checks the sidecar first and refuses a different scikit-learn or torch
version or a changed file. The Week 4 app must run the versions recorded there and load only models
from this repository: the hash shows that the file is the one saved, not that it is safe.
"""

import hashlib
import io
import json
import platform
from importlib.metadata import version as package_version
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

from dcct.physics.chiller import chiller
from dcct.physics.drycooler import dispatch_fws, size_drycooler
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.props import PropertyRangeError, enthalpy, enthalpy_inv, props
from dcct.physics.pump import fws_operating_point, size_fws_pump
from dcct.surrogate.evaluate import OUT_OF_RANGE_STATUS
from dcct.surrogate.features import FEATURE_COLUMNS, build_features

POLY_DEGREE = 2  # SPEC §10 baseline 1: ridge on 2nd-order polynomial features
SIDECAR_PACKAGES = ("scikit-learn", "numpy", "scipy", "pandas", "joblib")
LOAD_CHECKED = ("scikit-learn", "torch")  # another version of these refuses to load (D39)
PARTS_OF_P_TOTAL = ("P_IT_W", "W_pump_tcs_W", "W_pump_fws_W", "W_fan_W", "W_chiller_W")


def ridge_pipeline(alpha: float) -> Pipeline:
    """Scale, 2nd-order polynomial expansion, scale again, ridge (SPEC §10; D31).

    Args:
        alpha: L2 penalty on the scaled polynomial terms [-].
    """
    return make_pipeline(StandardScaler(), PolynomialFeatures(POLY_DEGREE, include_bias=False),
                         StandardScaler(), Ridge(alpha=alpha))


def tune_alphas(features_train: pd.DataFrame, Y_train: pd.DataFrame,
                features_val: pd.DataFrame, Y_val: pd.DataFrame, alphas: list[float],
                targets: list[str],
                columns: tuple[str, ...] = FEATURE_COLUMNS) -> dict[str, float]:
    """The alpha with the lowest validation RMSE, per target (rule 8: no test rows).

    Args:
        features_train, features_val: ``build_features`` rows [-].
        Y_train, Y_val: solver rows with a column per target [unit of the target].
        alphas: candidate penalties [-]; the first of equal scores wins.
        targets: columns to fit [-].
        columns: the features the ridge sees [-].

    Returns:
        {target: alpha}.
    """
    Xt, Xv = (f[list(columns)].to_numpy(float) for f in (features_train, features_val))
    best = {}
    for target in targets:
        yt, yv = Y_train[target].to_numpy(float), Y_val[target].to_numpy(float)
        rmse = [np.sqrt(np.mean((ridge_pipeline(a).fit(Xt, yt).predict(Xv) - yv) ** 2))
                for a in alphas]
        best[target] = alphas[int(np.argmin(rmse))]
    return best


class RidgeSurrogate:
    """One ridge pipeline per target on ``feature_columns``; unpickling needs this module."""

    def __init__(self, alphas: dict[str, float],
                 feature_columns: tuple[str, ...] = FEATURE_COLUMNS):
        self.alphas = dict(alphas)
        self.targets = tuple(self.alphas)
        self.feature_columns = tuple(feature_columns)
        self.pipelines: dict[str, Pipeline] = {}

    def fit(self, features: pd.DataFrame, Y: pd.DataFrame) -> "RidgeSurrogate":
        """Fit every target on solved rows.

        Args:
            features: ``build_features`` rows [-].
            Y: solver rows with a column per target [unit of the target], no NaN.
        """
        X = features[list(self.feature_columns)].to_numpy(float)
        self.pipelines = {t: ridge_pipeline(a).fit(X, Y[t].to_numpy(float))
                          for t, a in self.alphas.items()}
        return self

    def predict(self, features: pd.DataFrame) -> pd.DataFrame:
        """Predicted targets, same index as ``features``."""
        X = features[list(self.feature_columns)].to_numpy(float)
        return pd.DataFrame({t: p.predict(X) for t, p in self.pipelines.items()},
                            index=features.index)


def w_pump_fws_W(V_fws_frac: np.ndarray, cfg: dict) -> np.ndarray:
    """FWS pump electric power, closed form (SPEC §5.4; D17, D31).

    The FWS system curve is Δp = c·V² and the closed-form speed s ∝ V keeps V/s, hence η_pump,
    constant, so W = W(V_design)·(V/V_design)³ = W_ref·V_fws_frac³. W_ref comes from
    ``fws_operating_point`` at V_fws_frac = 1 (721.15 W for the reference rack). The cube law
    is guarded by ``tests/test_surrogate.py`` against the solver and the stored dataset.

    Args:
        V_fws_frac: FWS flow as a fraction of ``v_fws_design_lpm`` [-].
        cfg: full config.

    Returns:
        W_pump_fws [W].
    """
    design_m3s = lpm_to_m3s(cfg["v_fws_design_lpm"])
    W_ref_W = fws_operating_point(design_m3s, size_fws_pump(cfg), cfg)["W_pump_W"]
    return W_ref_W * np.asarray(V_fws_frac, float) ** 3


def tcs_heat_W(P_IT_W: pd.Series, W_pump_tcs_W: pd.Series, cfg: dict) -> np.ndarray:
    """Heat the TCS loop passes to the facility water in the CDU [W]: P_IT + the TCS pump heat,
    W_pump_tcs·eta_motor_vfd (SPEC §5.3, §5.5; D20).

    Args:
        P_IT_W: IT power per row [W].
        W_pump_tcs_W: TCS pump electric power per row [W].
        cfg: full config (``pump.eta_motor_vfd``).
    """
    return (np.asarray(P_IT_W, float)
            + np.asarray(W_pump_tcs_W, float) * cfg["pump"]["eta_motor_vfd"])


def fws_side_W(Q_cdu_W: np.ndarray, inputs: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Fan power, chiller power and cooling mode from the CDU heat (SPEC §5.6; D38).

    Nothing is learned here: ``dispatch_fws`` and ``chiller`` are the solver's own. The facility
    water takes the CDU heat and then the FWS pump heat (D20), so the dry-cooler inlet follows
    from its enthalpy balance. From ``tcs_heat_W`` of the solver's P_IT and W_pump_tcs the result
    agrees with the solver only to its loop tolerance (about 0.005 W), not exactly.

    Args:
        Q_cdu_W: heat into the facility water in the CDU, per row [W].
        inputs: ``T_fws_set`` [°C], ``T_amb`` [°C], ``V_fws_frac`` [-], same rows in order.
        cfg: full config.

    Returns:
        DataFrame, index of ``inputs``: ``W_fan_W``, ``W_chiller_W`` [W] and ``mode``. A row
        whose water leaves the property table gets NaN powers and mode
        ``out_of_property_range``; its coolant is then above the C4 limit (SPEC §5.8).

    Raises:
        ValueError: no positive load (``dispatch_fws``).
    """
    water, eta = cfg["fws_fluid"], cfg["pump"]["eta_motor_vfd"]
    sized = size_drycooler(cfg)
    frac = inputs["V_fws_frac"].to_numpy(float)
    heat_W = np.asarray(Q_cdu_W, float) + w_pump_fws_W(frac, cfg) * eta
    design_m3s = lpm_to_m3s(cfg["v_fws_design_lpm"])
    rows = []
    for q_W, f, T_set_C, T_amb_C in zip(heat_W, frac, inputs["T_fws_set"].to_numpy(float),
                                        inputs["T_amb"].to_numpy(float), strict=True):
        try:
            m_kgs = props(water, T_set_C)["rho"] * design_m3s * f
            T_dc_in_C = enthalpy_inv(water, enthalpy(water, T_set_C) + q_W / m_kgs)
            disp = dispatch_fws(T_dc_in_C, T_set_C, T_amb_C, m_kgs, sized, cfg)
        except PropertyRangeError:
            rows.append((np.nan, np.nan, OUT_OF_RANGE_STATUS))
            continue
        W_chiller_W = chiller(disp["Q_trim_W"], T_set_C, T_amb_C, cfg)["W_chiller_W"]
        rows.append((disp["W_fan_W"], W_chiller_W, disp["mode"]))
    return pd.DataFrame(rows, columns=["W_fan_W", "W_chiller_W", "mode"], index=inputs.index)


def predict_all(model: RidgeSurrogate, inputs: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Learned targets plus the closed-form FWS pump power and P_total (SPEC §5.7).

    Args:
        model: fitted ``RidgeSurrogate``.
        inputs: solver-input columns [units as in ``solve_rack``].
        cfg: full config.

    Returns:
        The model's targets, ``W_pump_fws_W`` [W] and ``P_total_W`` = P_IT + W_pump_tcs +
        W_pump_fws + W_fan + W_chiller [W], same index as ``inputs``.
    """
    pred = model.predict(build_features(inputs, cfg))
    pred["W_pump_fws_W"] = w_pump_fws_W(inputs["V_fws_frac"].to_numpy(float), cfg)
    pred["P_total_W"] = pred[list(PARTS_OF_P_TOTAL)].sum(axis=1)
    return pred


def save_model(model, path: Path, meta: dict) -> None:
    """Write ``path`` (joblib) and ``path.with_suffix(".json")`` with versions, hash and ``meta``.

    Args:
        model: fitted ``RidgeSurrogate``, or the final system (``dcct.surrogate.checks``).
        path: model file, e.g. ``ridge.joblib`` [-].
        meta: JSON-serialisable provenance (dataset, split, σ̂, config hashes); the keys
            ``versions`` and ``model_sha256`` are set here, and for a ``RidgeSurrogate`` also
            ``features``, ``targets`` and ``alphas``. The final system adds the torch version.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    ridge = isinstance(model, RidgeSurrogate)
    packages = SIDECAR_PACKAGES if ridge else (*SIDECAR_PACKAGES, "torch")
    versions = ({p: package_version(p) for p in packages}
                | {"python": platform.python_version()})
    sidecar = meta | {"versions": versions,
                      "model_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    if ridge:
        sidecar |= {"features": list(model.feature_columns), "targets": list(model.targets),
                    "alphas": model.alphas}
    path.with_suffix(".json").write_text(json.dumps(sidecar, indent=2, allow_nan=False) + "\n")


def load_model(path: Path):
    """Load a model saved by ``save_model``; only from a trusted source (joblib runs code).

    Every check is made before the file is unpickled. Versions are compared without the build tag
    (torch ``2.16.0+cpu`` is ``2.16.0``). A sidecar without ``model_sha256`` (D31) is not checked
    for a changed file. Config hashes in the sidecar are information only here: a saved model
    predicts from the config stored inside it. ``run_surrogate_test.py --score-test`` does refuse
    changed settings.

    Args:
        path: model file [-].

    Returns:
        The saved model.

    Raises:
        FileNotFoundError: the model file or its sidecar is missing.
        RuntimeError: another scikit-learn or torch version than the sidecar records, or a file
            whose SHA-256 differs from the recorded one.
    """
    path = Path(path)
    sidecar = json.loads(path.with_suffix(".json").read_text())
    for package in LOAD_CHECKED:
        if package not in sidecar["versions"]:
            continue
        saved = sidecar["versions"][package].split("+")[0]
        installed = package_version(package).split("+")[0]
        if saved != installed:
            raise RuntimeError(f"load_model: {path.name} was saved with {package} {saved}, "
                               f"installed is {installed}; install {saved} or refit")
    data = path.read_bytes()
    if sidecar.get("model_sha256", digest := hashlib.sha256(data).hexdigest()) != digest:
        raise RuntimeError(f"load_model: {path.name} does not match the SHA-256 in its sidecar")
    return joblib.load(io.BytesIO(data))
