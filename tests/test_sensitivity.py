"""Global sensitivity (SPEC §9; decisions.md D27): worst corner, mapping and Sobol wrapper."""

import copy
import itertools

import numpy as np
import pandas as pd
import pytest
from SALib.sample import sobol as sobol_sample
from SALib.test_functions import Ishigami

from dcct.physics.config import load_config
from dcct.physics.solve_rack import solve_rack
from dcct.sensitivity.sobol import (
    SENSITIVITY_CONFIG,
    apply_parameters,
    check_statuses,
    point_inputs,
    problem,
    run_study,
    sobol_indices,
    solve_samples,
)

CFG = load_config()
SENS = load_config(SENSITIVITY_CONFIG)
NAMES = [p["name"] for p in SENS["parameters"]]
POINTS = tuple(SENS["points"])
# eta_II and the fan fraction only act after the TCS loop has been solved.
LOOP_PARAMS = ("R_jc_KW", "R_tim_Kcm2W", "f_leak", "beta_perK", "cdu_approach_K", "eta_max")
# Owner's cross-check of the worst corner (2026-12-15): kappa [-], T_j_max [degC].
CORNER_EXPECTED = {"legacy": (0.21, 62.0), "W32": (0.34, 78.0), "W40": (0.51, 92.0)}


def _bounds(name: str) -> tuple[float, float]:
    spec = SENS["parameters"][NAMES.index(name)]
    return spec["min"], spec["max"]


def _defaults() -> list[float]:
    golden = CFG["golden_rack_inputs"]
    out = []
    for spec in SENS["parameters"]:
        if "input" in spec:
            out.append(golden[spec["input"]])
            continue
        value = CFG
        for key in spec["key"].split("."):
            value = value[key]
        out.append(value)
    return out


def _worst() -> dict:
    """Runaway-worst end of each loop parameter: the maximum, except for the pump efficiency."""
    return {n: _bounds(n)[0 if n == "eta_max" else 1] for n in LOOP_PARAMS}


def _solve(point: str, changes: dict) -> dict:
    values = [changes.get(n, d) for n, d in zip(NAMES, _defaults(), strict=True)]
    inputs, cfg = apply_parameters(values, point_inputs(point, SENS, CFG), SENS, CFG)
    return solve_rack(inputs, cfg)


def test_every_default_lies_inside_its_range():
    for name, default in zip(NAMES, _defaults(), strict=True):
        lo, hi = _bounds(name)
        assert lo <= default <= hi, name


@pytest.mark.parametrize("point", POINTS)
def test_worst_corner_solves_with_the_cross_checked_kappa_and_junction(point):
    out = _solve(point, _worst())
    kappa, T_j_C = CORNER_EXPECTED[point]
    assert out["kappa_max"] == pytest.approx(kappa, abs=0.02)
    assert out["T_j_max"] == pytest.approx(T_j_C, abs=1.0)


@pytest.mark.parametrize("point", POINTS)
def test_no_corner_is_closer_to_runaway_than_the_worst_one(point):
    """All 64 corners solve and none has a larger kappa, so the whole box is runaway-free."""
    worst = _solve(point, _worst())["kappa_max"]
    for corner in itertools.product(*(_bounds(n) for n in LOOP_PARAMS)):
        out = _solve(point, dict(zip(LOOP_PARAMS, corner, strict=True)))
        assert out["kappa_max"] <= worst + 1e-12, corner


@pytest.mark.parametrize("point", POINTS)
def test_default_values_reproduce_the_plain_solve_and_leave_cfg_alone(point):
    before_cfg, before_inputs = copy.deepcopy(CFG), point_inputs(point, SENS, CFG)
    inputs, cfg = apply_parameters(_defaults(), before_inputs, SENS, CFG)
    assert CFG == before_cfg and before_inputs == point_inputs(point, SENS, CFG)
    plain = solve_rack(point_inputs(point, SENS, CFG), CFG)
    mapped = solve_rack(inputs, cfg)
    for key in ("T_j_max", "P_total_W", "P_cool_W"):
        assert mapped[key] == plain[key]


@pytest.mark.parametrize(("name", "point", "output"), [
    ("R_jc_KW", "W32", "T_j_max"), ("R_tim_Kcm2W", "W32", "T_j_max"),
    ("f_leak", "W32", "P_total_W"), ("beta_perK", "W32", "P_total_W"),
    ("cdu_approach_K", "W32", "T_j_max"), ("eta_max", "W32", "P_cool_W"),
    ("eta_II", "legacy", "P_cool_W"), ("dry_cooler_fan_power_frac", "W32", "P_cool_W"),
])
def test_each_parameter_reaches_the_solver(name, point, output):
    lo, hi = _bounds(name)
    assert _solve(point, {name: lo})[output] != _solve(point, {name: hi})[output]


@pytest.mark.parametrize("name", ["eta_II", "dry_cooler_fan_power_frac"])
@pytest.mark.parametrize("point", POINTS)
def test_plant_parameters_do_not_move_the_junction(name, point):
    lo, hi = _bounds(name)
    assert _solve(point, {name: lo})["T_j_max"] == _solve(point, {name: hi})["T_j_max"]


def test_fan_power_fraction_has_no_effect_in_chiller_mode():
    lo, hi = _bounds("dry_cooler_fan_power_frac")
    a = _solve("legacy", {"dry_cooler_fan_power_frac": lo})
    b = _solve("legacy", {"dry_cooler_fan_power_frac": hi})
    assert a["mode"] == b["mode"] == "chiller" and a["P_cool_W"] == b["P_cool_W"]


def test_sobol_wrapper_matches_the_ishigami_closed_form():
    a, b = 7.0, 0.1
    ishigami = {"num_vars": 3, "names": ["x1", "x2", "x3"], "bounds": [[-np.pi, np.pi]] * 3}
    X = sobol_sample.sample(ishigami, 4096, calc_second_order=False, seed=1)
    result = sobol_indices(ishigami, Ishigami.evaluate(X, A=a, B=b), seed=1)
    V1 = 0.5 * (1 + b * np.pi**4 / 5) ** 2
    V2 = a**2 / 8
    V13 = 8 * b**2 * np.pi**8 / 225
    V = V1 + V2 + V13
    np.testing.assert_allclose(result["S1"], [V1 / V, V2 / V, 0.0], atol=0.02)
    np.testing.assert_allclose(result["ST"], [(V1 + V13) / V, V2 / V, V13 / V], atol=0.02)


@pytest.mark.parametrize("Y", [np.full(40, 1.0), np.r_[np.arange(39.0), np.nan]])
def test_sobol_indices_refuse_constant_or_missing_output(Y):
    with pytest.raises(ValueError):
        sobol_indices(problem(SENS), Y, seed=1)


def test_a_failed_sample_stops_the_study_with_counts():
    values = _defaults()
    # 10x the junction-to-case resistance, far outside the range, has no steady state.
    runaway = [0.1 if n == "R_jc_KW" else v for n, v in zip(NAMES, values, strict=True)]
    solved = solve_samples(np.array([values, runaway]), point_inputs("W40", SENS, CFG), SENS,
                           CFG, workers=1)
    assert list(solved["status"]) == ["ok", "runaway"]
    with pytest.raises(RuntimeError, match="runaway.*1"):
        check_statuses(solved, "W40")
    check_statuses(solved.iloc[:1], "W40")
    with pytest.raises(RuntimeError, match="not_converged.*1"):
        check_statuses(pd.DataFrame({"status": ["ok", "not_converged"]}), "W40")


def test_run_study_covers_every_point_output_and_parameter():
    indices, summary = run_study(SENS, CFG, n_base=4, workers=1)
    assert len(indices) == len(POINTS) * len(SENS["outputs"]) * len(NAMES)
    assert set(summary) == set(POINTS)
    assert sum(summary["legacy"]["modes"].values()) == 4 * (len(NAMES) + 2)
    assert {"point", "output", "parameter", "S1", "S1_conf", "ST", "ST_conf",
            "ST_half"} <= set(indices.columns)


def test_run_study_counts_samples_violating_c1():
    _, summary = run_study(SENS, CFG | {"T_j_lim_C": 0.0}, n_base=4, workers=1)
    assert all(s["c1_violated"] == s["rows"] for s in summary.values())
