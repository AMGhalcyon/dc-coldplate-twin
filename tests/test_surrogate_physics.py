"""Physics-consistency checks, Shapley values and timings of the candidate surrogate
(SPEC §10; decisions.md D35).

The fixtures solve a small Sobol sample with the Python solver; the operating dataset is not needed.
Tests that need torch or shap skip without them. The brute-force Shapley values run in CI; the
comparison with shap runs only where shap is installed (the ``ml`` extra, which CI does not take).
"""

import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.data.io import stored_table
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack_batch
from dcct.surrogate.checks import (
    chiller_power_W,
    energy_residual,
    fit_candidate,
    predict_candidate,
    shap_values,
    shapley_brute_force,
    t_j_and_p_total,
    t_j_max_C,
)
from dcct.surrogate.features import INPUT_COLUMNS, NO_AMB_COLUMNS, build_features
from dcct.surrogate.hybrid import comparison_splits
from dcct.surrogate.models import PARTS_OF_P_TOTAL
from dcct.surrogate.train import load_surrogate_config, make_splits
from dcct.surrogate.uncertainty import ensemble_predict

SMALL_CHECKS = {"n_background": 8, "n_explained": 6, "solver_rows": 1, "solver_background": 2,
                "batch_sizes": [1, 8], "batch_repeats": [1, 1], "n_timed_solves": 4,
                "timing_rounds": 2,
                "n_parallel_rows": 12, "workers": 1}


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def scfg():
    """The real config with tiny networks, few trees, short sweeps and small samples."""
    real = load_surrogate_config()
    return real | {"mlp": real["mlp"] | {"width": 16, "max_epochs": 15, "batch_size": 64},
                   "gbm": real["gbm"] | {"max_iter": 40},
                   "sweeps": {"per_input": 20, "points": 5},
                   "checks": real["checks"] | SMALL_CHECKS}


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
def candidate(sample, split, cfg, scfg):
    pytest.importorskip("torch")
    return fit_candidate(build_features(sample, cfg), sample, split, cfg, scfg)


def _inputs(sample, n):
    return sample[sample.status == "ok"][list(INPUT_COLUMNS)].astype(float).iloc[:n]


T_AMB = INPUT_COLUMNS.index("T_amb")
SHAP_NOISE_K = 1e-8  # what shap leaves for an input the model cannot see (D37)


def _known(X):
    """f = 2a − b + 3bc with column d unused, and a second output g = a."""
    a, b, c = (X[k].to_numpy() for k in ("a", "b", "c"))
    return np.column_stack([2 * a - b + 3 * b * c, a])


def _known_problem():
    rng = np.random.default_rng(0)
    rows, background = (pd.DataFrame(rng.uniform(-1, 1, (n, 4)), columns=list("abcd"))
                        for n in (5, 7))
    return rows, background


# --- the coolant energy balance ---------------------------------------------------------------


def test_the_solver_closes_the_coolant_energy_balance_and_a_shift_shows(sample, cfg):
    solved = sample[sample.status == "ok"].iloc[:40]
    got = energy_residual(solved, cfg)
    assert np.abs(got.residual_K).max() < 1e-9
    assert np.abs(got.residual_share).max() < 1e-10
    shifted = energy_residual(solved.assign(T_tcs_ret=solved.T_tcs_ret + 1.0), cfg)
    np.testing.assert_allclose(shifted.residual_K, 1.0, rtol=1e-9)
    assert (shifted.residual_share > 0).all()


# --- the candidate system ----------------------------------------------------------------------


def test_p_total_is_the_sum_of_its_parts_and_t_j_is_the_ensemble_mean(candidate, sample):
    X = _inputs(sample, 30)
    pred = predict_candidate(candidate, X)
    np.testing.assert_allclose(pred.P_total_W, pred[list(PARTS_OF_P_TOTAL)].sum(axis=1),
                               rtol=1e-12)
    mean = np.mean([m.predict_t_j(X) for m in candidate.members], axis=0)
    np.testing.assert_allclose(pred.T_j_max, mean, rtol=1e-12)
    np.testing.assert_array_equal(t_j_and_p_total(candidate, X),
                                  pred[["T_j_max", "P_total_W"]].to_numpy())


def test_evaluating_each_cop_pair_once_changes_no_value(candidate, sample, cfg):
    X = _inputs(sample, 20)
    X = pd.concat([X, X.iloc[::-1]], ignore_index=True)  # every (T_fws_set, T_amb) twice
    want = candidate.hurdle.chiller_forms(build_features(X, cfg))["per_mode_expected"]
    np.testing.assert_array_equal(chiller_power_W(candidate.hurdle, X), want)


def test_the_candidate_t_j_does_not_see_t_amb(candidate, sample):
    assert all(m.ridge.feature_columns == NO_AMB_COLUMNS for m in candidate.members)
    X = _inputs(sample, 30)
    want = ensemble_predict(candidate.members, X)[0]
    np.testing.assert_array_equal(t_j_max_C(candidate.members, X), want)  # distinct rows: unchanged
    # the same rows elsewhere in a batch and at another outdoor temperature
    both = pd.concat([X, X.assign(T_amb=X.T_amb + 3.0).iloc[::-1]], ignore_index=True)
    got = predict_candidate(candidate, both).T_j_max.to_numpy()
    np.testing.assert_array_equal(got[:30], got[30:][::-1])


# --- Shapley values ----------------------------------------------------------------------------


def test_the_brute_force_shapley_values_of_a_known_function():
    rows, background = _known_problem()
    values, base = shapley_brute_force(_known, rows, background)
    a, b, c = (rows[k].to_numpy() for k in ("a", "b", "c"))
    A, B, C = (background[k].to_numpy() for k in ("a", "b", "c"))
    # f = 2a − b + 3bc: the linear terms are exact; the product 3bc is shared between b and c
    phi_a = 2 * (a - A.mean())
    BC = (B * C).mean()
    phi_b = -(b - B.mean()) + 1.5 * (b * c - B.mean() * c + b * C.mean() - BC)
    phi_c = 1.5 * (b * c - b * C.mean() + B.mean() * c - BC)
    np.testing.assert_allclose(values[:, :, 0], np.column_stack([phi_a, phi_b, phi_c, 0 * a]),
                               atol=1e-12)
    np.testing.assert_allclose(values[:, 0, 1], a - A.mean(), atol=1e-12)
    np.testing.assert_allclose(base, _known(background).mean(axis=0), atol=1e-12)
    np.testing.assert_allclose(base + values.sum(axis=1), _known(rows), atol=1e-12)


def test_shap_agrees_with_the_brute_force_on_a_known_function():
    pytest.importorskip("shap")
    rows, background = _known_problem()
    values, base = shap_values(_known, rows, background)
    want, want_base = shapley_brute_force(_known, rows, background)
    np.testing.assert_allclose(values, want, atol=1e-12)
    np.testing.assert_allclose(base, want_base, atol=1e-12)


def test_shap_agrees_with_the_brute_force_on_the_fitted_candidate(candidate, sample):
    pytest.importorskip("shap")
    X = _inputs(sample, 40)
    rows, background = X.iloc[:3], X.iloc[20:28]

    def predict(inputs):
        return t_j_and_p_total(candidate, inputs)

    values, base = shap_values(predict, rows, background)
    want, want_base = shapley_brute_force(predict, rows, background)
    scale = np.array([1.0, 1000.0])  # K, W
    np.testing.assert_allclose(values / scale, want / scale, atol=1e-5)
    np.testing.assert_allclose(base / scale, want_base / scale, atol=1e-5)
    np.testing.assert_allclose((base + values.sum(axis=1)) / scale, predict(rows) / scale,
                               atol=1e-5)


def test_the_shapley_value_of_t_amb_for_t_j_is_exactly_zero(candidate, sample):
    X = _inputs(sample, 40)

    def predict(inputs):
        return t_j_and_p_total(candidate, inputs)

    values = shapley_brute_force(predict, X.iloc[:3], X.iloc[20:28])[0]
    assert (values[:, T_AMB, 0] == 0.0).all()
    assert np.abs(values[:, T_AMB, 1]).max() > 0  # the chiller does see T_amb


def test_shap_gives_t_amb_nothing_for_t_j(candidate, sample):
    pytest.importorskip("shap")
    X = _inputs(sample, 40)
    values = shap_values(lambda x: t_j_and_p_total(candidate, x), X.iloc[:3], X.iloc[20:28])[0]
    # Not 0: shap splits its calls, so paired rows can sit at different places in a batch (about
    # 1e-8 K each, float32), and it sums signed outputs. The exact value is the brute force's.
    assert np.abs(values[:, T_AMB, 0]).max() < SHAP_NOISE_K


def test_shap_keeps_every_background_row():
    pytest.importorskip("shap")
    rng = np.random.default_rng(1)
    rows, background = (pd.DataFrame(rng.uniform(0, 1, (n, 2)), columns=list("ab"))
                        for n in (2, 130))  # more than shap's default of 100

    def predict(X):
        return (X.a * X.b).to_numpy()[:, None]

    base = shap_values(predict, rows, background)[1]
    np.testing.assert_allclose(base, predict(background).mean(axis=0), rtol=1e-12)


# --- the script --------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def script():
    pytest.importorskip("torch")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_surrogate_checks")


def _changed_test_rows(sample, scfg):
    changed = sample.copy()
    test = make_splits(sample, scfg)["random"]["test"]
    for column in [*scfg["targets"], "P_total_W"]:
        changed.loc[changed.index[test], column] *= 3.0
    return changed


def test_the_checks_stage_writes_every_check_and_reads_no_test_row(script, candidate, sample,
                                                                   split, cfg, scfg, bounds,
                                                                   tmp_path, monkeypatch):
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    tables = []
    for name, data in (("a", sample), ("b", _changed_test_rows(sample, scfg))):
        path, figure = tmp_path / f"{name}.csv", tmp_path / f"{name}.png"
        script.checks_stage(candidate, data, split, cfg, scfg, bounds, path, figure)
        tables.append(pd.read_csv(path))
        assert figure.stat().st_size > 0
    pd.testing.assert_frame_equal(*tables, check_exact=True)
    quantity = set(tables[0].quantity)
    assert {"T_j_max", "P_total_W", "C1", "mode", "coolant_rise_residual_K",
            "energy_residual_share", "sweep_u", "sweep_V_fws_frac", "W_fan_W",
            "T_j_residual_vs_T_amb_bin_00",
            "T_j_residual_vs_gpus_in_series_bin_01"} <= quantity
    negative = tables[0][tables[0].metric == "share_negative"]
    assert set(negative.quantity) == set(PARTS_OF_P_TOTAL)


def test_the_shap_stage_reports_both_backgrounds_without_test_rows(script, candidate, sample,
                                                                   split, cfg, scfg, tmp_path,
                                                                   monkeypatch):
    pytest.importorskip("shap")
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    tables = []
    for name, data in (("a", sample), ("b", _changed_test_rows(sample, scfg))):
        path, figure = tmp_path / f"{name}.csv", tmp_path / f"{name}.png"
        script.shap_stage(candidate, data, split, cfg, scfg, path, figure)
        tables.append(pd.read_csv(path))
        assert figure.stat().st_size > 0
    pd.testing.assert_frame_equal(*tables, check_exact=True)
    table = tables[0]
    assert {"background_a", "background_b", "solver_check"} <= set(table.run)
    ranks = table[(table.run == "background_a") & (table.quantity == "P_total_W")
                  & (table.metric == "rank")]
    assert sorted(ranks.value) == list(range(1, len(INPUT_COLUMNS) + 1))
    solver = table[(table.run == "solver_check") & (table.quantity == "T_j_max")]
    value = solver.set_index(["input", "metric"]).value
    assert value["T_amb", "solver_mean_abs_shap"] == 0.0  # T_j_max does not see T_amb (D26)
    assert value["T_amb", "surrogate_mean_abs_shap"] == 0.0  # and nor does the candidate (D37)
    explained = table[(table.run != "solver_check") & (table.quantity == "T_j_max")
                      & (table.input == "T_amb") & (table.metric == "mean_abs_shap")]
    assert len(explained) == 2 and (explained.value < SHAP_NOISE_K).all()


def test_the_timing_stage_times_both_systems(script, candidate, sample, split, cfg, scfg, bounds,
                                             tmp_path, monkeypatch):
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    path = tmp_path / "timing.csv"
    script.timing_stage(candidate, sample, split, cfg, scfg, bounds, path)
    table = pd.read_csv(path)
    per_row = table[table.metric == "ms_per_row"]
    assert set(per_row[per_row.system == "surrogate"].rows_per_call) == {1, 8}
    assert {"surrogate", "solver"} <= set(per_row.system)
    assert (per_row.value > 0).all()


# --- the D35 files the D36 rules read (D37) ----------------------------------------------------


@pytest.fixture(scope="module")
def uq_script(script):
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_surrogate_uq")


def test_the_committed_d35_files_still_give_the_numbers_d36_compared_with(uq_script):
    got = uq_script.current_values(REPO_ROOT / "reports", 1)
    want = {"MAE": 0.005961, "P99": 0.025417, "violation_rate": 0.0108, "max_violation": 0.019022}
    np.testing.assert_allclose([got[k] for k in want], list(want.values()), rtol=1e-3)


def test_the_checks_script_writes_none_of_the_d35_names(script):
    paths = script.output_paths(REPO_ROOT / "reports", 1)
    d35 = {"surrogate_checks_validation_v1.csv", "surrogate_shap_v1.csv",
           "surrogate_timing_v1.csv", "surrogate_physics_checks.png", "surrogate_shap.png"}
    assert len(paths) == 5 and not d35 & {p.name for p in paths.values()}


def test_an_overwritten_d35_checks_file_is_refused(uq_script, tmp_path):
    for name in ("surrogate_uq_validation_v1.csv", "surrogate_checks_validation_v1.csv"):
        (tmp_path / name).write_bytes((REPO_ROOT / "reports" / name).read_bytes())
    path = tmp_path / "surrogate_checks_validation_v1.csv"
    table = pd.read_csv(path)
    table.loc[(table.quantity == "T_j_max") & (table.metric == "MAE"), "value"] = 0.0013
    table.to_csv(path, index=False)
    with pytest.raises(ValueError, match="overwritten"):
        uq_script.current_values(tmp_path, 1)
