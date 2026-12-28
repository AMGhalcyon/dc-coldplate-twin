"""Operational optimizer, solver check, V-OPT inputs and the mode switches (SPEC §11.1; D40).

The optimizer tests use the committed model, as CI does (D39). V-OPT itself is not run here.
"""

import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.annual.weather import ANNUAL_CONFIG
from dcct.optimize import operational, verify
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.constraints import dew_point
from dcct.physics.solve_rack import ConvergenceError, solve_rack
from dcct.surrogate.checks import predict_candidate
from dcct.surrogate.models import load_model

MODEL = REPO_ROOT / "models" / "surrogate_final_v1.joblib"


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def settings():
    return operational.load_optimize_config()


@pytest.fixture(scope="module")
def coarse(settings):
    return settings | {"grid": {"T_fws_set": 8, "s_tcs": 6, "V_fws_frac": 5}}


@pytest.fixture(scope="module")
def model():
    pytest.importorskip("torch")
    return load_model(MODEL)


def _mild(cfg, **changes):
    values = {"u": 0.7, "T_amb": 15.0, "T_dew_C": dew_point(24.0, 0.5, cfg), "w_class": "W32"}
    return operational.condition(cfg=cfg, **(values | changes))


def _grid_best(model, cond, cfg, settings, z):
    lo, hi = operational.box(cond, cfg, settings)
    points = operational.grid_points(lo, hi, settings)
    P_W, g = operational.evaluate(model, points, cond, z, cfg, settings)
    P_W = np.where((g <= 0).all(axis=1), P_W, np.inf)
    return points[P_W.argmin()], P_W.min()


def test_settings_take_z_sigma_and_bounds_from_their_sources(settings):
    assert settings["z0"] == 1.645
    assert settings["sigma"]["T_j_max"] == 0.0020
    assert settings["bounds"]["T_fws_set"] == [15, 45]
    assert settings["bounds"]["V_fws_frac"] == [0.40, 1.20]


@pytest.mark.parametrize("bad", [{"u": 1.2}, {"T_amb": float("nan")}, {"w_class": "W99"}],
                         ids=["u above 1", "missing T_amb", "unknown class"])
def test_a_bad_condition_is_refused(cfg, bad):
    with pytest.raises(ValueError, match="condition"):
        _mild(cfg, **bad)


def test_margins_agree_with_the_solver_flags(cfg, settings):
    """z = 0 on solver outputs: a margin is positive exactly where the solver sets the flag."""
    T_dew_C = dew_point(cfg["room"]["T_room_C"], 0.7, cfg)
    base = cfg["golden_rack_inputs"] | {"RH_room": 0.7}
    rows = pd.DataFrame([solve_rack(base | {"u": u, "T_fws_set": T, "s_tcs": s}, cfg)
                         for u in (0.4, 1.0) for T in (15.0, 45.0) for s in (0.3, 0.9, 1.0)])
    g = operational.margins(rows, T_dew_C, 0.0, settings["sigma"], cfg)
    for flag in operational.LIMITS:
        np.testing.assert_array_equal(g[flag].to_numpy() > 0, rows[flag].to_numpy(bool), flag)
    for flag in ("C1", "C2", "C5"):  # both outcomes present, so the check is not vacuous
        assert 0 < rows[flag].sum() < len(rows), flag


def test_margins_move_every_limit_inward_and_reject_missing_values(cfg, settings):
    row = pd.DataFrame({"T_j_max": [89.999], "T_tcs_sup": [20.001], "T_tcs_ret": [64.999],
                        "V_tcs_lpm": [180.0], "Re_max": [1999.99]})
    T_dew_C = 18.0
    loose = operational.margins(row, T_dew_C, 0.0, settings["sigma"], cfg)
    assert (loose <= 0).all(axis=None)
    tight = operational.margins(row, T_dew_C, 1.645, settings["sigma"], cfg)
    assert (tight[["C1", "C2", "C4", "C6"]] > 0).all(axis=None)
    assert tight.C5[0] > loose.C5[0]
    missing = operational.margins(row.assign(Re_max=np.nan), T_dew_C, 0.0, settings["sigma"], cfg)
    assert np.isinf(missing["C6"]).all()


def test_optimum_is_in_the_box_and_not_worse_than_its_grid(model, cfg, coarse):
    cond = _mild(cfg)
    found = operational.optimize_operation(model, cond, coarse["z0"], cfg, coarse)
    lo, hi = operational.box(cond, cfg, coarse)
    assert found["feasible"]
    assert (found["x"] >= lo).all() and (found["x"] <= hi).all()
    assert hi[0] == 32
    assert found["P_total_W"] <= _grid_best(model, cond, cfg, coarse, coarse["z0"])[1]


@pytest.mark.parametrize("kind", ["feasible but worse", "cheaper but infeasible"])
def test_a_bad_slsqp_end_keeps_the_grid_point(model, cfg, coarse, monkeypatch, kind):
    cond = _mild(cfg, u=1.0, T_amb=30.0)
    lo, hi = operational.box(cond, cfg, coarse)
    x_grid, P_grid_W = _grid_best(model, cond, cfg, coarse, coarse["z0"])
    points = operational.grid_points(lo, hi,
                                     {"grid": {"T_fws_set": 15, "s_tcs": 15, "V_fws_frac": 9}})
    P_W, g = operational.evaluate(model, points, cond, coarse["z0"], cfg, coarse)
    ok = (g <= 0).all(axis=1)
    wanted = ok & (P_W > P_grid_W) if kind == "feasible but worse" else ~ok & (P_W < P_grid_W)
    assert wanted.any(), f"no {kind} point to end on"
    bad_end = (points[wanted][0] - lo) / (hi - lo)
    monkeypatch.setattr(operational, "minimize",
                        lambda *a, **k: type("R", (), {"x": bad_end})())
    found = operational.optimize_operation(model, cond, coarse["z0"], cfg, coarse)
    np.testing.assert_array_equal(found["x"], x_grid)
    assert found["P_total_W"] == pytest.approx(P_grid_W, abs=0.01)
    assert not found["slsqp_used"]


def test_slsqp_moves_the_stalled_case_along_the_limit(model, cfg, settings):
    """u = 1, 45 degC, W32: the best grid point is 266 W above the optimum (planning trial)."""
    cond = _mild(cfg, u=1.0, T_amb=45.0, T_dew_C=dew_point(24.0, 0.3, cfg))
    found = operational.optimize_operation(model, cond, settings["z0"], cfg, settings)
    assert found["slsqp_used"]
    assert _grid_best(model, cond, cfg, settings, settings["z0"])[1] - found["P_total_W"] >= 200


def test_solver_check_reports_the_dew_point_limit_from_t_dew(cfg):
    x = np.array([30.0, 0.7, 0.8])
    out, violations = verify.solver_check(x, _mild(cfg), cfg)
    assert violations == {}
    humid = _mild(cfg, T_dew_C=out["T_tcs_sup"])  # room dew point at the supply temperature
    violations = verify.solver_check(x, humid, cfg)[1]
    assert list(violations) == ["C2"]
    assert violations["C2"] == pytest.approx(cfg["constraints"]["dew_margin_K"])


def test_a_failed_solve_is_a_violation(cfg, monkeypatch):
    def fail(*args):
        raise ConvergenceError("no", [1.0])

    monkeypatch.setattr(verify, "solve_rack", fail)
    out, violations = verify.solver_check(np.array([30.0, 0.7, 0.8]), _mild(cfg), cfg)
    assert out is None
    assert list(violations) == ["not_converged"]


def _rejecting(monkeypatch, times):
    """``solver_check`` that rejects the first ``times`` calls on C1, then tells the truth."""
    real, calls = verify.solver_check, []

    def check(x, cond, cfg):
        calls.append(x)
        out, violations = real(x, cond, cfg)
        return out, {"C1": 0.001} if len(calls) <= times else violations

    monkeypatch.setattr(verify, "solver_check", check)


def test_one_rejection_raises_z_once(model, cfg, coarse, monkeypatch):
    _rejecting(monkeypatch, 1)
    result = verify.verified_optimum(model, _mild(cfg), cfg, coarse)
    assert result["status"] == "verified" and not result["fallback"]
    assert result["n_rejected"] == 1
    assert result["z"] == pytest.approx(coarse["z0"] + 0.5)
    assert result["history"][0]["z"] == coarse["z0"]
    assert result["history"][0]["violations"] == {"C1": 0.001}


def test_persistent_rejection_stops_after_six_steps(model, cfg, coarse, monkeypatch):
    _rejecting(monkeypatch, 99)
    result = verify.verified_optimum(model, _mild(cfg), cfg, coarse)
    assert result["status"] == "not_verified"
    assert result["n_rejected"] == 7 and len(result["history"]) == 7
    assert result["z"] == pytest.approx(coarse["z0"] + 3.0)
    assert result["violations"] == {"C1": 0.001}
    assert np.isfinite(result["T_fws_set"]) and np.isfinite(result["P_total_W"])


def test_no_feasible_point_at_a_higher_z_is_not_verified(model, cfg, coarse, monkeypatch):
    real = operational.optimize_operation

    def shrinking(model, cond, z, cfg, settings):
        return real(model, cond, z, cfg, settings) | {"feasible": z == settings["z0"]}

    monkeypatch.setattr(verify, "optimize_operation", shrinking)
    _rejecting(monkeypatch, 99)
    result = verify.verified_optimum(model, _mild(cfg), cfg, coarse)
    assert result["status"] == "not_verified"
    assert result["n_rejected"] == 1
    assert result["history"][-1]["violations"] is None


def test_an_impossible_dew_point_is_infeasible(model, cfg, coarse):
    result = verify.verified_optimum(model, _mild(cfg, T_dew_C=60.0), cfg, coarse)
    assert result["status"] == "infeasible" and not result["fallback"]
    assert "C2" in result["violations"]
    assert result["n_rejected"] == 1


def test_a_least_violating_point_the_solver_accepts_is_a_marked_fallback(model, cfg, coarse,
                                                                         monkeypatch):
    real = verify.solver_check
    monkeypatch.setattr(verify, "solver_check", lambda x, cond, cfg: (real(x, cond, cfg)[0], {}))
    result = verify.verified_optimum(model, _mild(cfg, T_dew_C=60.0), cfg, coarse)
    assert result["status"] == "verified" and result["fallback"]


@pytest.mark.parametrize(("T_amb", "outside"), [(47.7, True), (-13.2, True), (15.0, False)])
def test_temperatures_outside_the_dataset_range_run_and_are_flagged(model, cfg, coarse, T_amb,
                                                                    outside):
    result = verify.verified_optimum(model, _mild(cfg, T_amb=T_amb), cfg, coarse)
    assert result["status"] == "verified"
    assert result["T_amb_outside_dataset"] is outside


def _weather(T_amb_peak, T_dew_peak, n=48):
    T_amb = np.linspace(-2.0, 20.0, n)
    T_amb[5] = T_amb_peak
    T_dew_C = np.linspace(-5.0, 10.0, n)
    T_dew_C[7] = T_dew_peak
    return pd.DataFrame({"time_local": pd.date_range("2025-01-01", periods=n, freq="h"),
                         "T_amb": T_amb, "T_dew_C": T_dew_C})


@pytest.fixture(scope="module")
def weather():
    ashburn = _weather(22.0, 27.0)
    ashburn.loc[9, "T_amb"] = -13.0
    return {"phoenix": _weather(47.0, 12.0), "ashburn": ashburn, "dublin": _weather(21.0, 11.0)}


@pytest.fixture(scope="module")
def annual():
    return load_config(ANNUAL_CONFIG)


def test_vopt_conditions_are_ten_per_class_with_the_hard_hours(weather, annual, cfg, settings):
    table = verify.vopt_conditions(weather, annual, cfg, settings)
    assert table.groupby("w_class").size().to_dict() == {"W32": 10, "W40": 10}
    hard = table[table.case != "random"].set_index(["w_class", "case"])
    assert hard.loc[("W32", "hottest_phoenix"), ["site", "workload", "T_amb"]].tolist() == [
        "phoenix", "training", 47.0]
    assert hard.loc[("W32", "coldest_ashburn"), ["site", "workload", "T_amb"]].tolist() == [
        "ashburn", "inference", -13.0]
    assert hard.loc[("W40", "most_humid_ashburn"), "T_dew_C"] == 27.0
    assert hard.loc[("W40", "highest_load"), "workload"] == "training"
    random = table[table.case == "random"]
    assert sorted(random.groupby(["w_class", "site", "workload"]).size()) == [1] * 12
    assert table.u.between(0.1, 1.0).all()
    pd.testing.assert_frame_equal(table, verify.vopt_conditions(weather, annual, cfg, settings))


def test_timing_conditions_are_eight_per_cell(weather, annual, cfg, settings):
    table = verify.timing_conditions(weather, annual, cfg, settings)
    assert len(table) == 96
    assert set(table.groupby(["w_class", "site", "workload"]).size()) == {8}
    assert not table.duplicated(["w_class", "site", "workload", "time_local"]).any()


def test_best_of_the_solver_grid(cfg, settings):
    tiny = settings | {"grid": {"T_fws_set": 3, "s_tcs": 3, "V_fws_frac": 2}}
    conditions = pd.DataFrame([
        {"w_class": "W32", "u": 1.0, "T_amb": 30.0, "T_dew_C": 5.0},
        {"w_class": "W40", "u": 0.5, "T_amb": 5.0, "T_dew_C": 60.0}])
    solved = verify.vopt_grid(conditions, cfg, tiny, workers=1)
    assert len(solved) == 2 * 18
    rows = solved[solved.condition == 0]
    first = verify.best_feasible(rows, verify.row_condition(conditions.iloc[0], cfg), cfg)
    ok = (rows[["C1", "C4", "C5", "C6", "C7"]] == 0).all(axis=1) & (
        rows.T_tcs_sup >= 5.0 + cfg["constraints"]["dew_margin_K"])
    assert first["grid_n_feasible"] == ok.sum() > 0
    assert first["grid_P_total_W"] == rows[ok].P_total_W.min()
    nothing = verify.best_feasible(solved[solved.condition == 1],
                                   verify.row_condition(conditions.iloc[1], cfg), cfg)
    assert nothing["grid_n_feasible"] == 0 and np.isnan(nothing["grid_P_total_W"])


@pytest.fixture(scope="module")
def script():
    pytest.importorskip("torch")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_optimizer")


def test_vopt_passes_only_a_verified_setting_within_one_percent(script, cfg, settings,
                                                                monkeypatch, tmp_path):
    """One row each: within 1 %; not verified although cheaper; 2 % above; no feasible grid."""
    cases = [("verified", 1.005), ("not_verified", 0.99), ("verified", 1.02), ("verified", 1.0)]
    conditions = pd.DataFrame([{"w_class": "W32", "u": 0.7, "T_amb": 15.0, "T_dew_C": 5.0}] * 4)
    results = iter([{"status": status, "P_total_W": 1e5 * ratio, "P_cool_W": 2000.0}
                    for status, ratio in cases])
    grid = pd.DataFrame({"condition": range(4), "status": "ok", "C1": [0.0, 0.0, 0.0, 1.0],
                         "C4": 0.0, "C5": 0.0, "C6": 0.0, "C7": 0.0, "T_tcs_sup": 30.0,
                         "P_total_W": 1e5, "T_fws_set": 30.0, "s_tcs": 0.5, "V_fws_frac": 0.6})
    monkeypatch.setattr(script, "_timed", lambda *a: next(results))
    monkeypatch.setattr(script, "solved_grid", lambda *a: grid)
    table = script.vopt_table(None, conditions, cfg, settings, 1, tmp_path / "grid.parquet")
    assert table["passed"].tolist() == [True, False, False, False]


# The D38 check, scripted: conditions picked because the solver's mode changes along the sweep.
SWEEPS = [("T_fws_set", 20.0, 45.0, {}),
          ("V_fws_frac", 0.4, 1.2, {"T_amb": 29.0}),
          ("s_tcs", 0.3, 1.0, {"T_amb": 26.0})]


@pytest.mark.parametrize(("name", "lo", "hi", "fixed"), SWEEPS, ids=[s[0] for s in SWEEPS])
def test_p_total_through_the_cooling_mode_switches(model, cfg, name, lo, hi, fixed):
    base = {"u": 0.9, "T_amb": 30.0, "T_fws_set": 32.0, "s_tcs": 0.7, "V_fws_frac": 0.9,
            "R_tim_Kcm2W": 0.03, "phi_UA": 1.0, "gpus_in_series": 1} | fixed
    inputs = pd.DataFrame([base | {name: v} for v in np.linspace(lo, hi, 25)])
    solver = pd.DataFrame([solve_rack(row | {"RH_room": 0.4}, cfg)
                           for row in inputs.to_dict("records")])
    surrogate = predict_candidate(model, inputs)
    assert solver["mode"].nunique() > 1
    np.testing.assert_allclose(surrogate.P_total_W, solver.P_total_W, rtol=0, atol=10.0)
    if name != "s_tcs":
        assert surrogate.P_total_W.to_numpy().argmin() == solver.P_total_W.to_numpy().argmin()
