"""Residual-hybrid T_j_max candidates (SPEC §10 model 4; decisions.md D33).

The fixtures solve a small Sobol sample with the Python solver; the operating dataset is not needed.
"""

import importlib
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import HistGradientBoostingRegressor

from dcct.data.io import stored_table
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack_batch
from dcct.surrogate.evaluate import SIGMA_LABEL
from dcct.surrogate.features import build_features, physics_0d
from dcct.surrogate.gbm import T_J_FEATURES, monotonicity_sweeps
from dcct.surrogate.hybrid import (
    CANDIDATES,
    REFERENCE,
    comparison_splits,
    fit_hybrid,
    t_j_report,
)
from dcct.surrogate.models import RidgeSurrogate
from dcct.surrogate.train import SPLIT_NAMES, load_surrogate_config, make_splits


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def scfg():
    """The real config with a small tree cap and few sweeps, so the fits take seconds."""
    real = load_surrogate_config()
    return real | {"gbm": real["gbm"] | {"max_iter": 80},
                   "sweeps": {"per_input": 100, "points": 9}}


@pytest.fixture(scope="module")
def bounds():
    return load_config(REPO_ROOT / "config" / "sampling_bounds.json")


@pytest.fixture(scope="module")
def sample(cfg, bounds):
    table = sobol_inputs(bounds, 9, DATASET_SEED)
    return stored_table(solve_rack_batch(table, cfg)).reset_index(drop=True)


@pytest.fixture(scope="module")
def split(sample, scfg):
    return comparison_splits(sample, scfg)["random"]


@pytest.fixture(scope="module")
def fitted(sample, split, cfg, scfg):
    """(refit models, train-only probes, sigma) by name."""
    return fit_hybrid(build_features(sample, cfg), sample, split, cfg, scfg)


def test_every_candidate_and_the_ridge_reference_are_fitted(fitted):
    for models in fitted:
        assert set(models) == set(CANDIDATES) | {REFERENCE}


def test_prediction_is_the_base_plus_the_predicted_residual(fitted, sample, cfg, scfg):
    model = fitted[1]["0d_free"]
    residual = model.residual.predict(sample[list(T_J_FEATURES)])
    base = physics_0d(sample, cfg, scfg)["T_j_max"].to_numpy()
    np.testing.assert_allclose(model.predict_t_j(sample), base + residual, rtol=1e-12)


def test_the_constrained_hybrid_never_violates_its_two_signs(fitted, bounds):
    got = monotonicity_sweeps(fitted[1]["0d_monotone"].predict_t_j, bounds, per_input=250,
                              points=25, seed=1).set_index("input")
    for name in ("R_tim_Kcm2W", "V_fws_frac"):
        assert got.violation_rate[name] == 0 and got.max_violation[name] <= 1e-9


def test_wrong_step_share_counts_the_steps_against_the_sign(bounds):
    def zigzag(x):
        return np.tile([0.0, 1.0, 0.5, 2.0, 3.0], len(x) // 5)  # one of four steps goes down

    got = monotonicity_sweeps(zigzag, bounds, per_input=4, points=5, seed=1).set_index("input")
    assert got.wrong_step_share["u"] == 0.25
    assert got.wrong_step_share["V_fws_frac"] == 0.75  # sign -1: the three rises are wrong
    assert (got.violation_rate == 1.0).all()


def test_the_comparison_splits_hold_no_random_test_row_and_no_test_set(sample, scfg):
    test = set(make_splits(sample, scfg)["random"]["test"])
    splits = comparison_splits(sample, scfg)
    assert set(splits) == set(SPLIT_NAMES)
    for split in splits.values():
        assert set(split) == {"train", "val"}
        assert not (set(split["train"]) | set(split["val"])) & test


def test_changing_the_random_test_rows_changes_no_sigma_and_no_prediction(fitted, sample, split,
                                                                          cfg, scfg):
    changed = sample.copy()
    test = make_splits(sample, scfg)["random"]["test"]
    changed.loc[changed.index[test], "T_j_max"] *= 3.0
    models, probes, sigma = fit_hybrid(build_features(sample, cfg), changed, split, cfg, scfg)
    assert sigma == fitted[2]
    for name in models:
        for got, want in ((models, fitted[0]), (probes, fitted[1])):
            np.testing.assert_array_equal(got[name].predict_t_j(sample),
                                          want[name].predict_t_j(sample))


def test_failed_rows_are_not_used_for_fitting(fitted, sample, split, cfg, scfg):
    failed = sample.iloc[[0]].assign(T_j_max=np.nan, status="out_of_property_range")
    df = pd.concat([sample, failed], ignore_index=True)
    with_failed = split | {"train": np.append(split["train"], len(df) - 1)}
    probes, sigma = fit_hybrid(build_features(df, cfg), df, with_failed, cfg, scfg)[1:]
    assert sigma == fitted[2]
    for name, probe in probes.items():
        np.testing.assert_array_equal(probe.predict_t_j(sample),
                                      fitted[1][name].predict_t_j(sample))


def _solved_rows(sample, split, name):
    return split[name][(sample.status.to_numpy() == "ok")[split[name]]]


def _refit_here(sample, features, alphas, rows):
    ridge = RidgeSurrogate(alphas).fit(features.iloc[rows], sample.iloc[rows])
    return ridge.predict(features)["T_j_max"].to_numpy()


def test_the_train_only_ridge_uses_the_train_rows_only(fitted, sample, split, cfg):
    probe = fitted[1][REFERENCE]
    want = _refit_here(sample, build_features(sample, cfg), probe.base.keywords["ridge"].alphas,
                       _solved_rows(sample, split, "train"))
    np.testing.assert_allclose(probe.predict_t_j(sample), want, rtol=1e-12)


def test_the_refit_residual_is_on_the_refit_ridge(fitted, sample, split, cfg, scfg):
    models = fitted[0]
    features = build_features(sample, cfg)
    rows = np.concatenate([_solved_rows(sample, split, k) for k in ("train", "val")])
    base = _refit_here(sample, features, models[REFERENCE].base.keywords["ridge"].alphas, rows)
    got = models["ridge_free"].residual
    params = got.get_params()
    X = features[list(T_J_FEATURES)]
    want = HistGradientBoostingRegressor(
        max_leaf_nodes=params["max_leaf_nodes"], max_iter=params["max_iter"],
        learning_rate=scfg["gbm"]["learning_rate"], random_state=scfg["seed"],
        early_stopping=False,
    ).fit(X.iloc[rows], (sample.T_j_max.to_numpy() - base)[rows])
    np.testing.assert_allclose(got.predict(X), want.predict(X), rtol=0, atol=1e-10)


def test_report_has_errors_false_safe_and_every_sweep_for_each_model(fitted, sample, split, cfg,
                                                                     scfg, bounds):
    _, probes, sigma = fitted
    predictors = {n: m.predict_t_j for n, m in probes.items()}
    got = t_j_report(predictors, sigma, sample.iloc[split["val"]], cfg, scfg, bounds)
    for name in predictors:
        keys = set(zip(got[got.model == name].quantity, got[got.model == name].metric,
                       strict=True))
        assert {("T_j_max", "MAE"), ("T_j_max", "P99"), ("T_j_max", "max_abs"),
                ("T_j_max", "sigma_K"), ("C1", "rate_of_pred_safe")} <= keys
        for swept in ("u", "T_fws_set", "R_tim_Kcm2W", "V_fws_frac"):
            assert {(f"sweep_{swept}", m) for m in
                    ("violation_rate", "wrong_step_share", "max_violation")} <= keys


def test_the_other_surrogate_modules_do_not_import_torch():
    modules = "evaluate, features, gbm, hybrid, models, train"
    code = f"import sys; from dcct.surrogate import {modules}; assert 'torch' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_the_script_writes_every_split_with_the_sigma_label(sample, cfg, scfg, bounds, tmp_path,
                                                            monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    script = importlib.import_module("run_surrogate_hybrid")
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    path = tmp_path / "hybrid.csv"
    script.validation_stage(sample, build_features(sample, cfg), cfg, scfg, bounds, path)
    table = pd.read_csv(path)
    assert set(table.split) == set(SPLIT_NAMES)
    assert (table.note[table.quantity == "C1"] == SIGMA_LABEL).all()
