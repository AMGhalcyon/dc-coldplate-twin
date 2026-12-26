"""Physics-consistency checks, Shapley values and timings of the candidate surrogate
(SPEC §10; decisions.md D35).

The fixtures solve a small Sobol sample with the Python solver; the operating dataset is not needed.
Tests that need torch or shap skip without them. The brute-force Shapley values run in CI; the
comparison with shap runs only where shap is installed (the ``ml`` extra, which CI does not take).
"""

import dataclasses
import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.data.io import OFFICIAL_DIR, load_dataset, stored_table
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.props import enthalpy, props
from dcct.physics.solve_rack import solve_rack_batch
from dcct.surrogate.checks import (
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
from dcct.surrogate.models import PARTS_OF_P_TOTAL, fws_side_W, tcs_heat_W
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
def final():
    return load_config(REPO_ROOT / "config" / "surrogate_final.json")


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
    np.testing.assert_array_equal(pred.T_j_max, ensemble_predict(candidate.members, X)[0])
    assert (pred.W_fan_W >= 0).all() and (pred.W_chiller_W >= 0).all()
    np.testing.assert_array_equal(t_j_and_p_total(candidate, X),
                                  pred[["T_j_max", "P_total_W"]].to_numpy())


# --- the facility side, closed form (D38) ------------------------------------------------------

FWS_COLUMNS = ["W_fan_W", "W_chiller_W"]
# Owner, D38. From the solver's P_IT and W_pump_tcs the CDU heat is known only to its loop
# tolerance: 1e-6 K x about 16.4 kW/K (largest TCS capacity rate) = 0.016 W of heat, x at most
# about 0.31 W of fan or chiller power per W of heat = 0.005 W, doubled. Never raise it.
FWS_FROM_LOAD_W = 0.01
FWS_FROM_RETURN_W = 1e-6  # from the solver's own CDU outlet temperature: round-off


def _assert_fws_side(rows, heat_W, cfg, atol_W):
    got = fws_side_W(heat_W, rows, cfg)
    np.testing.assert_allclose(got[FWS_COLUMNS], rows[FWS_COLUMNS], rtol=0, atol=atol_W)
    assert (got["mode"] == rows["mode"]).all()
    assert list(got.index) == list(rows.index)


def _assert_fws_side_is_the_solvers(rows, cfg):
    """Both checks: from P_IT and W_pump_tcs, and from the stored facility return temperature."""
    _assert_fws_side(rows, tcs_heat_W(rows.P_IT_W, rows.W_pump_tcs_W, cfg), cfg, FWS_FROM_LOAD_W)
    water, design_m3s = cfg["fws_fluid"], lpm_to_m3s(cfg["v_fws_design_lpm"])
    heat_W = [props(water, r.T_fws_set)["rho"] * design_m3s * r.V_fws_frac
              * (enthalpy(water, r.T_fws_ret) - enthalpy(water, r.T_fws_set))
              for r in rows.itertuples()]
    _assert_fws_side(rows, np.array(heat_W), cfg, FWS_FROM_RETURN_W)


def test_the_fws_side_on_the_solvers_load_is_the_solver(cfg, bounds):
    table = sobol_inputs(bounds, 6, DATASET_SEED)
    table = pd.concat([table, table.assign(T_amb=-15.0), table.assign(T_amb=50.0)],
                      ignore_index=True)  # outside the sampling box too
    solved = stored_table(solve_rack_batch(table, cfg))
    solved = solved[solved.status == "ok"]
    assert set(solved["mode"]) == {"free", "partial", "chiller"}
    _assert_fws_side_is_the_solvers(solved, cfg)


@pytest.mark.skipif(not (OFFICIAL_DIR / "operating_v1.parquet").exists(),
                    reason="dataset v1 not built")
def test_the_fws_side_on_the_solvers_load_matches_the_stored_validation_rows(cfg):
    df = load_dataset(1)[0].reset_index(drop=True)
    val = df.iloc[comparison_splits(df, load_surrogate_config())["random"]["val"]]
    _assert_fws_side_is_the_solvers(val[val.status == "ok"], cfg)


def test_water_outside_the_property_table_marks_only_its_row(sample, cfg):
    rows = sample[sample.status == "ok"].iloc[:3]
    heat_W = tcs_heat_W(rows.P_IT_W, rows.W_pump_tcs_W, cfg)
    heat_W[1] = 1e6  # far beyond what the water table can carry
    got = fws_side_W(heat_W, rows, cfg)
    assert got["mode"].iloc[1] == "out_of_property_range"
    assert got[FWS_COLUMNS].iloc[1].isna().all()
    pd.testing.assert_frame_equal(got.iloc[[0, 2]],
                                  fws_side_W(heat_W[[0, 2]], rows.iloc[[0, 2]], cfg),
                                  check_exact=True)


def test_the_hottest_corner_of_the_box_stays_inside_the_water_table(cfg, bounds):
    corner = {c: bounds[c]["max"] for c in INPUT_COLUMNS if c != "gpus_in_series"}
    corner |= {"V_fws_frac": bounds["V_fws_frac"]["min"], "gpus_in_series": 1.0}
    got = fws_side_W(np.array([131.5e3]), pd.DataFrame([corner]), cfg)  # above the dataset's max
    assert got["mode"].iloc[0] != "out_of_property_range"


class _Overloaded:
    """The load network with one row's load pushed out of the water table."""

    def __init__(self, loads, position, column="P_IT_W"):
        self.loads, self.position, self.column = loads, position, column

    def predict(self, inputs):
        pred = self.loads.predict(inputs)
        pred.iloc[self.position, pred.columns.get_loc(self.column)] = 1e6
        return pred


def test_an_overloaded_row_is_infeasible_and_the_batch_goes_on(candidate, sample, cfg):
    X = _inputs(sample, 4)
    plain = predict_candidate(candidate, X)
    pred = predict_candidate(dataclasses.replace(candidate, loads=_Overloaded(candidate.loads, 2)),
                             X)
    assert pred.C4_infeasible.iloc[2] and pred["mode"].iloc[2] == "out_of_property_range"
    assert pred[["W_fan_W", "W_chiller_W", "P_total_W"]].iloc[2].isna().all()
    pd.testing.assert_frame_equal(pred.drop(pred.index[2]), plain.drop(plain.index[2]),
                                  check_exact=True)
    limit_C = cfg["constraints"]["T_tcs_ret_max_C"]
    np.testing.assert_array_equal(plain.C4_infeasible, plain.T_tcs_ret > limit_C)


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
                                                                   final,
                                                                   tmp_path, monkeypatch):
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    tables = []
    for name, data in (("a", sample), ("b", _changed_test_rows(sample, scfg))):
        path, figure = tmp_path / f"{name}.csv", tmp_path / f"{name}.png"
        script.checks_stage(candidate, data, split, cfg, scfg, final, bounds, path, figure)
        tables.append(pd.read_csv(path))
        assert figure.stat().st_size > 0
    pd.testing.assert_frame_equal(*tables, check_exact=True)
    quantity = set(tables[0].quantity)
    assert {"T_j_max", "P_total_W", "C1", "mode", "coolant_rise_residual_K",
            "energy_residual_share", "sweep_u", "sweep_V_fws_frac", "W_fan_W",
            "T_j_residual_vs_T_amb_bin_00",
            "T_j_residual_vs_gpus_in_series_bin_01", "acceptance", "margin",
            "worst_P_total_W", "out_of_property_range"} <= quantity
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


def test_the_slope_stage_divides_by_both_steps_and_lines_up_the_rows(script, sample, split,
                                                                     cfg, scfg, bounds, final,
                                                                     tmp_path, monkeypatch):
    def linear(scale):
        return lambda x: scale * (3 * x.T_fws_set + 5 * x.s_tcs + 7 * x.V_fws_frac).to_numpy()

    monkeypatch.setattr(script, "predict_candidate", lambda model, x: pd.DataFrame(
        {"P_total_W": linear(2.0)(x)}))
    monkeypatch.setattr(script, "generate", lambda x, *args, **kwargs: (pd.DataFrame(
        {"P_total_W": linear(1.0)(x), "mode": "free"}), None))
    small = final | {"slopes": final["slopes"] | {"n_rows": 6}}
    path = tmp_path / "slopes.csv"
    script.slope_stage(None, sample, split, cfg, scfg, small, bounds, path)
    table = pd.read_csv(path)
    value = table[table.subset == "all"].set_index(["input", "metric"]).value
    for column, slope in (("T_fws_set", 3.0), ("s_tcs", 5.0), ("V_fws_frac", 7.0)):
        assert value[column, "n"] == 6
        np.testing.assert_allclose(value[column, "mean_abs_solver_slope"], slope, rtol=1e-9)
        np.testing.assert_allclose(value[column, "max_abs"], slope, rtol=1e-9)  # 2x against 1x
    assert set(table.subset) <= {"all", "same_mode", "mode_switch"}


def test_a_solved_row_without_a_prediction_fails_the_gate(script, candidate, sample, split, cfg,
                                                          scfg, bounds, final, tmp_path,
                                                          monkeypatch):
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    at = int(np.flatnonzero((sample.status.to_numpy() == "ok")[split["val"]])[0])
    loads = _Overloaded(candidate.loads, at, "W_pump_tcs_W")
    path = tmp_path / "gate.csv"
    script.checks_stage(dataclasses.replace(candidate, loads=loads), sample, split, cfg, scfg,
                        final, bounds, path, tmp_path / "gate.png")
    table = pd.read_csv(path)
    gate = table[table.quantity == "acceptance"].set_index("metric")
    assert set(gate.index) == set(final["targets"])
    for name in ("P_total_MAPE", "fan_min_W"):
        assert np.isnan(gate.value[name]) and gate.note[name].startswith("fail")
    on_off = table[(table.quantity == "mode") & (table.metric == "accuracy_on_off")].value.item()
    assert on_off < 1.0  # an unpredicted row is never counted as right
    n = table[(table.quantity == "out_of_property_range") & (table.metric == "n_solved_rows")]
    assert n.value.item() == 1


def test_the_bands_stage_scores_each_stress_split_without_test_rows(script, sample, cfg, scfg,
                                                                   final, tmp_path):
    tables = []
    for name, data in (("a", sample), ("b", _changed_test_rows(sample, scfg))):
        path = tmp_path / f"{name}.csv"
        script.bands_stage(data, cfg, scfg, final, path)
        tables.append(pd.read_csv(path))
    pd.testing.assert_frame_equal(*tables, check_exact=True)
    assert set(tables[0].split) == set(script.STRESS_SPLITS)
    unpredicted = tables[0][tables[0].quantity == "out_of_property_range"]
    assert set(unpredicted.split) == set(script.STRESS_SPLITS)


def test_the_acceptance_rows_judge_every_target(script, final):
    values = {"T_j_MAE_K": 0.001, "T_j_P99_K": 0.01, "P_total_MAPE": 0.02,
              "chiller_MAPE": 0.001, "on_off_accuracy": 1.0, "false_safe_rate": 0.0,
              "coverage_two_sided": 0.95, "fan_min_W": -1.0}
    assert set(values) == set(final["targets"])
    note = script.acceptance_rows(values, final["targets"]).set_index("metric").note
    failed = {name for name in values if note[name].startswith("fail")}
    assert failed == {"P_total_MAPE", "coverage_two_sided", "fan_min_W"}


# --- the D35 files the D36 rules read (D37) ----------------------------------------------------


@pytest.fixture(scope="module")
def uq_script(script):
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_surrogate_uq")


def test_the_final_t_j_metrics_are_d37s_bit_for_bit():
    reports = REPO_ROOT / "reports"
    d37, final = (pd.read_csv(reports / f"surrogate_checks_{name}_validation_v1.csv")
                  for name in ("no_amb", "final"))
    keys = ["quantity", "metric", "value"]
    d37, final = (t.loc[t.quantity == "T_j_max", keys].reset_index(drop=True)
                  for t in (d37, final))
    pd.testing.assert_frame_equal(final, d37, check_exact=True)


def test_the_committed_d35_files_still_give_the_numbers_d36_compared_with(uq_script):
    got = uq_script.current_values(REPO_ROOT / "reports", 1)
    want = {"MAE": 0.005961, "P99": 0.025417, "violation_rate": 0.0108, "max_violation": 0.019022}
    np.testing.assert_allclose([got[k] for k in want], list(want.values()), rtol=1e-3)


def test_the_checks_script_writes_none_of_the_d35_or_d37_names(script):
    paths = script.output_paths(REPO_ROOT / "reports", 1)
    assert len(paths) == 7 and all("_final" in p.name for p in paths.values())


def test_an_overwritten_d35_checks_file_is_refused(uq_script, tmp_path):
    for name in ("surrogate_uq_validation_v1.csv", "surrogate_checks_validation_v1.csv"):
        (tmp_path / name).write_bytes((REPO_ROOT / "reports" / name).read_bytes())
    path = tmp_path / "surrogate_checks_validation_v1.csv"
    table = pd.read_csv(path)
    table.loc[(table.quantity == "T_j_max") & (table.metric == "MAE"), "value"] = 0.0013
    table.to_csv(path, index=False)
    with pytest.raises(ValueError, match="overwritten"):
        uq_script.current_values(tmp_path, 1)
