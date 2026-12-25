"""The T_j_max candidate whose ridge base does not see T_amb, and the D36 rules (decisions.md D36).

The fixtures solve a small Sobol sample with the Python solver; the operating dataset is not needed.
Tests that need torch skip without it; the saved D31 ridge test skips where the file is not built.
"""

import copy
import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.data.io import stored_table
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.props import _table
from dcct.physics.solve_rack import solve_rack_batch
from dcct.surrogate.features import (
    FEATURE_COLUMNS,
    INPUT_COLUMNS,
    NO_AMB_COLUMNS,
    build_features,
)
from dcct.surrogate.hybrid import comparison_splits
from dcct.surrogate.models import RidgeSurrogate, load_model
from dcct.surrogate.train import load_surrogate_config, make_splits
from dcct.surrogate.uncertainty import (
    ensemble_predict,
    interval_score,
    paired_bootstrap_ci,
)

NAME = "ridge_mlp_no_amb"
SAVED_D31 = REPO_ROOT / "data" / "generated" / "surrogate_ridge_random_v1.joblib"


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def scfg():
    """The real config with a tiny network, few epochs, short sweeps and few resamples."""
    real = load_surrogate_config()
    return real | {"mlp": real["mlp"] | {"width": 16, "max_epochs": 15, "batch_size": 64},
                   "sweeps": {"per_input": 20, "points": 5},
                   "uq": real["uq"] | {"near_limit": {"seed": 1, "window_K": 40.0, "n_solve": 60,
                                                      "n_pool": 300},
                                       "bootstrap": {"seed": 2, "n_resamples": 200}},
                   "boundary_band_K": 30.0}


@pytest.fixture(scope="module")
def bounds():
    return load_config(REPO_ROOT / "config" / "sampling_bounds.json")


@pytest.fixture(scope="module")
def sample(cfg, bounds):
    table = sobol_inputs(bounds, 9, DATASET_SEED)
    return stored_table(solve_rack_batch(table, cfg)).reset_index(drop=True)


@pytest.fixture(scope="module")
def features(sample, cfg):
    return build_features(sample, cfg)


@pytest.fixture(scope="module")
def split(sample, scfg):
    return comparison_splits(sample, scfg)["random"]


@pytest.fixture(scope="module")
def mlp():
    pytest.importorskip("torch")
    return importlib.import_module("dcct.surrogate.mlp")


@pytest.fixture(scope="module")
def model(mlp, features, sample, split, cfg, scfg):
    return mlp.fit_mlp(features, sample, split, cfg, scfg, names=(NAME,))[0][NAME]


def _points(sample, cfg):
    """A few rows whose T_fws_set is clear of the property-table nodes, where the slope jumps."""
    nodes = _table(cfg["hydraulics"]["tcs_fluid"])[:, 0] - cfg["cdu_approach_K"]
    X = sample[list(INPUT_COLUMNS)].astype(float)
    clear = np.min(np.abs(X.T_fws_set.to_numpy()[:, None] - nodes[None, :]), axis=1) > 0.01
    return X[clear].iloc[:12].reset_index(drop=True)


# --- the 10 columns and the ridge base ---------------------------------------------------------


def test_the_base_columns_are_the_features_without_the_two_that_see_t_amb(sample, cfg):
    assert NO_AMB_COLUMNS == tuple(c for c in FEATURE_COLUMNS
                                   if c not in ("T_amb", "T_fws_minus_amb_K"))
    assert len(NO_AMB_COLUMNS) == 10
    X = sample[list(INPUT_COLUMNS)].astype(float)
    pd.testing.assert_frame_equal(build_features(X, cfg)[list(NO_AMB_COLUMNS)],
                                  build_features(X.assign(T_amb=X.T_amb + 7.0),
                                                 cfg)[list(NO_AMB_COLUMNS)], check_exact=True)


def test_the_ridge_still_uses_all_twelve_columns_by_default():
    assert RidgeSurrogate({"T_j_max": 1.0}).feature_columns == FEATURE_COLUMNS


@pytest.mark.skipif(not SAVED_D31.is_file(),
                    reason=f"{SAVED_D31} is not in the repository; run scripts/run_surrogate.py")
def test_the_saved_d31_ridge_still_loads_and_predicts_the_same(cfg):
    X = pd.DataFrame({"u": [0.55, 0.95], "T_amb": [-5.0, 40.0], "T_fws_set": [20.0, 40.0],
                      "s_tcs": [0.9, 0.5], "V_fws_frac": [1.1, 0.6], "R_tim_Kcm2W": [0.02, 0.08],
                      "phi_UA": [0.95, 0.75], "gpus_in_series": [1.0, 2.0]})
    saved = load_model(SAVED_D31)
    assert saved.feature_columns == FEATURE_COLUMNS
    got = saved.predict(build_features(X, cfg))
    # recorded on 2026-12-25 from the file as saved before D36
    np.testing.assert_allclose(got.T_j_max, [48.62430485659377, 110.19303856861586], rtol=1e-9)
    np.testing.assert_allclose(got.W_fan_W, [518.6841334549534, 2150.3256262576015], rtol=1e-9)


# --- the candidate -----------------------------------------------------------------------------


def test_t_j_does_not_change_with_t_amb(model, sample):
    X = sample[list(INPUT_COLUMNS)].astype(float)
    assert model.ridge.feature_columns == NO_AMB_COLUMNS
    np.testing.assert_array_equal(model.predict_t_j(X.assign(T_amb=X.T_amb[::-1].to_numpy())),
                                  model.predict_t_j(X))


def test_the_torch_ridge_equals_the_scikit_learn_ridge(model, features):
    want = model.ridge.predict(features)["T_j_max"].to_numpy()
    np.testing.assert_allclose(model.ridge_t_j(features), want, rtol=1e-10)


def test_the_gradient_is_zero_for_t_amb_and_right_for_the_others(mlp, model, sample, cfg):
    double = copy.deepcopy(model).double()
    X = _points(sample, cfg)
    got = double.t_j_gradient(X)
    assert (got["T_amb"] == 0.0).all()
    for column in mlp.CONTINUOUS_INPUTS:
        up, down = X.copy(), X.copy()
        up[column] += 1e-6
        down[column] -= 1e-6
        want = (double.predict_t_j(up) - double.predict_t_j(down)) / 2e-6
        np.testing.assert_allclose(got[column], want, rtol=1e-5, atol=1e-5)


def test_the_ensemble_takes_the_candidate_name(mlp, features, sample, split, cfg, scfg, model):
    members = mlp.fit_ensemble(features, sample, split, cfg,
                               scfg | {"uq": scfg["uq"] | {"n_members": 2}}, name=NAME)
    assert all(m.ridge.feature_columns == NO_AMB_COLUMNS for m in members)
    X = sample[list(INPUT_COLUMNS)].astype(float)
    np.testing.assert_array_equal(members[0].predict_t_j(X), model.predict_t_j(X))
    assert ensemble_predict(members, X)[1].max() > 0


# --- the interval score and the paired bootstrap -----------------------------------------------


def test_the_interval_score_is_width_plus_the_penalty_outside():
    truth = np.array([1.0, -0.5, 2.5])
    got = interval_score(truth, np.zeros(3), np.full(3, 2.0), alpha=0.10)
    np.testing.assert_allclose(got, [2.0, 2.0 + 20 * 0.5, 2.0 + 20 * 0.5])


def test_the_paired_bootstrap_interval():
    mean, low, high = paired_bootstrap_ci(np.full(50, -0.25), seed=1, n_resamples=100)
    assert mean == low == high == -0.25
    diff = np.random.default_rng(0).normal(1.0, 1.0, 400)
    mean, low, high = paired_bootstrap_ci(diff, seed=1, n_resamples=2000)
    half = 1.96 * diff.std(ddof=1) / np.sqrt(len(diff))  # the normal approximation
    assert mean == diff.mean()
    np.testing.assert_allclose([low, high], [mean - half, mean + half], rtol=0.1)
    assert paired_bootstrap_ci(diff, seed=1, n_resamples=2000) == (mean, low, high)


# --- the script --------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def script():
    pytest.importorskip("torch")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_surrogate_uq")


CURRENT = {"MAE": 1.0, "P99": 1.0, "violation_rate": 0.0108, "max_violation": 0.019}


def _passing():
    """Tables that satisfy every rule, in the script's long format."""
    rows = [("random", "ensemble", "T_j_max", "MAE", 0.5),
            ("random", "ensemble", "T_j_max", "P99", 0.5)]
    for name in ("u", "T_fws_set", "R_tim_Kcm2W", "V_fws_frac"):
        rows += [("random", "ensemble", f"sweep_{name}", m, 0.0)
                 for m in ("violation_rate", "max_violation")]
    rows += [("random", "ensemble", f"T_j_residual_vs_T_amb_bin_{i:02d}", "MAE_K", 0.001 + i * 1e-5)
             for i in range(10)]
    rows += [("random", m, "C1_recalibrated", "rate_of_pred_safe", 0.0)
             for m in ("ensemble", "constant")]
    columns = ["split", "model", "quantity", "metric", "value"]
    validation = pd.DataFrame(rows, columns=columns)
    near = pd.DataFrame([("random", m, "limit_recalibrated", "false_safe_rate_upper95", 0.002)
                         for m in ("ensemble", "constant")]
                        + [("random", "ensemble_vs_constant", "interval_score", "ci_high", -0.001)],
                        columns=columns)
    return validation, near


def _set(table, value, **where):
    mask = np.logical_and.reduce([table[k] == v for k, v in where.items()])
    assert mask.any()
    return table.assign(value=np.where(mask, value, table.value))


def _verdicts(script, validation, near, scfg):
    out = script.d36_rules(validation, near, CURRENT, scfg)
    return out.set_index(["rule", "metric"])


def test_the_rules_pass_and_decide_per_point(script, scfg):
    validation, near = _passing()
    real = load_surrogate_config()
    out = _verdicts(script, validation, near, real)
    assert out.loc[("verdict", "candidate"), "note"] == "holds"
    assert out.loc[("verdict", "sigma"), "note"] == "per-point"
    out = _verdicts(script, validation, _set(near, 0.0001, quantity="interval_score"), real)
    assert out.loc[("verdict", "sigma"), "note"] == "constant"


@pytest.mark.parametrize("table, value, where", [
    ("validation", 2.0, {"metric": "MAE"}),
    ("validation", 1.0, {"metric": "P99"}),
    ("validation", 0.01, {"quantity": "sweep_u", "metric": "violation_rate"}),
    ("validation", 1.0, {"quantity": "T_j_residual_vs_T_amb_bin_03"}),
    ("validation", 0.006, {"model": "constant", "quantity": "C1_recalibrated"}),
    ("near", 0.006, {"model": "ensemble", "quantity": "limit_recalibrated"}),
])
def test_a_missed_rule_fails_and_sigma_is_not_revisited(script, table, value, where):
    tables = dict(zip(("validation", "near"), _passing(), strict=True))
    tables[table] = _set(tables[table], value, **where)
    out = _verdicts(script, tables["validation"], tables["near"], load_surrogate_config())
    assert out.loc[("verdict", "candidate"), "note"] == "fails"
    assert out.loc[("verdict", "sigma"), "note"] == "not revisited"


def test_one_missed_v_fws_limit_is_left_to_the_owner(script):
    validation, near = _passing()
    one = _set(validation, 0.02, quantity="sweep_V_fws_frac", metric="violation_rate")
    real = load_surrogate_config()
    assert (_verdicts(script, one, near, real).loc[("verdict", "candidate"), "note"]
            == "owner decides")
    both = _set(one, 0.5, quantity="sweep_V_fws_frac", metric="max_violation")
    assert _verdicts(script, both, near, real).loc[("verdict", "candidate"), "note"] == "fails"


def _changed_test_rows(sample, scfg):
    changed = sample.copy()
    test = make_splits(sample, scfg)["random"]["test"]
    changed.loc[changed.index[test], "T_j_max"] *= 3.0
    return changed


def test_the_no_amb_stages_write_the_rules_and_read_no_test_row(script, sample, cfg, scfg, bounds,
                                                                tmp_path, monkeypatch):
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    small = scfg | {"uq": scfg["uq"] | {"n_members": 2}}
    tables = []
    for name, data in (("a", sample), ("b", _changed_test_rows(sample, scfg))):
        feats = build_features(data, cfg)
        paths = [tmp_path / f"{name}_{k}.csv" for k in ("validation", "near")]
        figure = tmp_path / f"{name}.png"
        script.validation_stage(data, feats, cfg, small, paths[0], figure, n_jobs=1,
                                no_amb=True, bounds=bounds)
        script.near_limit_stage(data, feats, cfg, small, bounds, paths[1], n_jobs=1, no_amb=True)
        tables.append([pd.read_csv(p) for p in paths])
        assert figure.stat().st_size > 0
    for a, b in zip(*tables, strict=True):
        pd.testing.assert_frame_equal(a, b, check_exact=True)
    validation, near = tables[0]
    assert "quantile_gbm" not in set(validation.model) | set(near.model)
    assert {"sweep_V_fws_frac", "T_j_residual_vs_T_amb_bin_00"} <= set(validation.quantity)
    assert "interval_score" in set(near.quantity)
    counted = validation[(validation.split == "random") & (validation.model == "ensemble")
                         & (validation.quantity == "C1_recalibrated")
                         & (validation.metric == "n_false_safe")].value.sum()
    listed = validation[(validation.split == "random")
                        & validation.quantity.str.startswith("false_safe_recalibrated_point")
                        & (validation.model == "ensemble") & (validation.metric == "true_T_j_C")]
    assert len(listed) == counted
    rules = script.d36_rules(validation, near, CURRENT, small)
    assert set(rules.rule) >= {"MAE", "P99", "monotonicity", "t_amb_bins", "false_safe", "verdict"}
