"""leakage(): Appendix A leakage points, V13 root-in-bracket checks, error paths (§5.3, D14)."""

import itertools
import math

import pytest

from dcct.physics.config import load_config
from dcct.physics.leakage import ThermalRunawayError, leakage
from dcct.physics.plate_thermal import plate_thermal
from dcct.physics.props import props

REL_TOL = 1e-3
E9_ABS_K = 1e-8  # brentq xtol is 1e-9 K; |h'| <= 1 so |h(T_j)| is below this
LPM_TO_M3S = 1 / 60000

# Appendix A: same plate (props at 40 degC, 2 L/min), u = 1, TDP 1400 W.
APPENDIX_A_POINTS = [(25.0, 74.36, 1374.8), (35.0, 85.29, 1400.7), (45.0, 96.36, 1430.7)]


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def fluid_40C():
    return props("pg25", 40.0)


def _R_total(cfg, fluid, V_lpm):
    return plate_thermal(cfg["plate"], fluid, V_lpm * LPM_TO_M3S)["R_total_KW"]


@pytest.mark.parametrize(("T_in_C", "T_j_C", "P_gpu_W"), APPENDIX_A_POINTS)
def test_appendix_a_points(cfg, fluid_40C, T_in_C, T_j_C, P_gpu_W):
    out = leakage(T_in_C, _R_total(cfg, fluid_40C, 2.0), 1.0, cfg["gpu_tdp_W"], cfg["leakage"])
    assert out["T_j_C"] == pytest.approx(T_j_C, rel=REL_TOL)
    assert out["P_gpu_W"] == pytest.approx(P_gpu_W, rel=REL_TOL)
    # Appendix A text: kappa ~ 0.08-0.10 (compared at 2 s.f.).
    assert 0.08 <= round(out["kappa"], 2) <= 0.10


def test_solution_satisfies_e9(cfg, fluid_40C):
    R = _R_total(cfg, fluid_40C, 2.0)
    out = leakage(35.0, R, 1.0, cfg["gpu_tdp_W"], cfg["leakage"])
    assert out["T_j_C"] == pytest.approx(35.0 + out["P_gpu_W"] * R, abs=E9_ABS_K)
    assert out["residual_K"] <= E9_ABS_K
    assert out["P_gpu_W"] == pytest.approx(out["P_dyn_W"] + out["P_leak_W"], rel=1e-12)


def test_feedback_gain_is_dTj_dTin(cfg, fluid_40C):
    # feedback_gain = 1/(1 - kappa) = dT_j/dT_in (implicit differentiation of E9).
    R, tdp, leak = _R_total(cfg, fluid_40C, 2.0), cfg["gpu_tdp_W"], cfg["leakage"]
    out = leakage(35.0, R, 1.0, tdp, leak)
    dT = 1e-3
    slope = (leakage(35.0 + dT, R, 1.0, tdp, leak)["T_j_C"]
             - leakage(35.0 - dT, R, 1.0, tdp, leak)["T_j_C"]) / (2 * dT)
    assert out["feedback_gain"] == pytest.approx(1 / (1 - out["kappa"]), rel=1e-12)
    assert slope == pytest.approx(out["feedback_gain"], rel=1e-5)


def test_power_equals_tdp_at_reference_temperature(cfg, fluid_40C):
    # SPEC §5.3: at u = 1 and T_j = T_ref, P = TDP exactly.
    R = _R_total(cfg, fluid_40C, 2.0)
    tdp, leak = cfg["gpu_tdp_W"], cfg["leakage"]
    out = leakage(leak["T_ref_C"] - tdp * R, R, 1.0, tdp, leak)
    assert out["T_j_C"] == pytest.approx(leak["T_ref_C"], abs=1e-5)
    assert out["P_gpu_W"] == pytest.approx(tdp, rel=1e-8)


@pytest.mark.parametrize(("V_lpm", "T_in_C", "u"), list(itertools.product(
    [0.5, 1.0, 2.0, 3.0], [15.0, 25.0, 35.0, 45.0, 55.0], [0.3, 0.65, 1.0])))
def test_v13_root_in_bracket_and_stable(cfg, fluid_40C, V_lpm, T_in_C, u):
    # V13 (D14): root found in the bracket [T_in, T*] and kappa < 1 at the root.
    R = _R_total(cfg, fluid_40C, V_lpm)
    out = leakage(T_in_C, R, u, cfg["gpu_tdp_W"], cfg["leakage"])
    assert out["T_j_C"] > T_in_C
    assert out["kappa"] < 1  # equivalent to T_j < T*
    assert out["residual_K"] <= E9_ABS_K


def test_strong_feedback_with_steady_state_is_not_a_false_alarm(cfg):
    # beta = 1/K: a start above the root has kappa > 1, yet a stable steady state exists.
    # The old per-iterate kappa check raised here (decisions.md D13).
    leak = {**cfg["leakage"], "beta_perK": 1.0}
    out = leakage(35.0, 0.036, 1.0, cfg["gpu_tdp_W"], leak)
    assert out["kappa"] < 1
    assert out["T_j_C"] == pytest.approx(35.0 + out["P_gpu_W"] * 0.036, abs=1e-6)


@pytest.mark.parametrize(("V_lpm", "u"), [(0.3, 1.0), (0.3, 0.3), (2.0, 1.0)])
def test_runaway_threshold_is_exact(cfg, fluid_40C, V_lpm, u):
    R, tdp, leak = _R_total(cfg, fluid_40C, V_lpm), cfg["gpu_tdp_W"], cfg["leakage"]
    T_thr = leakage(0.0, R, u, tdp, leak)["T_in_runaway_C"]
    just_below = leakage(T_thr - 1e-6, R, u, tdp, leak)
    assert just_below["kappa"] < 1
    assert just_below["T_j_C"] == pytest.approx(T_thr - 1e-6 + just_below["P_gpu_W"] * R,
                                                abs=1e-6)
    with pytest.raises(ThermalRunawayError, match="thermal runaway"):
        leakage(T_thr + 1e-6, R, u, tdp, leak)


def test_threshold_equality_is_runaway(cfg, fluid_40C):
    # D14: at T_in = T_in_runaway the roots merge at T* (kappa = 1); counted as runaway.
    R, tdp, leak = _R_total(cfg, fluid_40C, 0.3), cfg["gpu_tdp_W"], cfg["leakage"]
    T_thr = leakage(0.0, R, 1.0, tdp, leak)["T_in_runaway_C"]
    with pytest.raises(ThermalRunawayError, match="thermal runaway"):
        leakage(T_thr, R, 1.0, tdp, leak)


@pytest.mark.parametrize(("R", "u"), [(0.079, 1.0), (0.079, 0.3), (0.2, 0.5), (0.036, 1.0)])
def test_within_rounding_of_threshold_never_returns_kappa_ge_1(cfg, R, u):
    # Closed-form threshold and solver round differently; a few ulps below T_in_runaway the
    # root may come out with kappa >= 1. That must raise runaway, never return a bad gain.
    tdp, leak = cfg["gpu_tdp_W"], cfg["leakage"]
    T_in_C = leakage(-1e3, R, u, tdp, leak)["T_in_runaway_C"]
    for _ in range(3):
        T_in_C = math.nextafter(T_in_C, -math.inf)
        try:
            out = leakage(T_in_C, R, u, tdp, leak)
        except ThermalRunawayError:
            continue
        assert out["kappa"] < 1
        assert math.isfinite(out["feedback_gain"]) and out["feedback_gain"] >= 1


def test_inlet_above_T_star_is_runaway(cfg):
    # T_in >= T* is subsumed by the closed-form test (T_in_runaway < T*).
    with pytest.raises(ThermalRunawayError, match="thermal runaway"):
        leakage(400.0, 0.036, 0.0, cfg["gpu_tdp_W"], cfg["leakage"])


@pytest.mark.parametrize(("T_in_C", "u"), [(35.0, 0.0), (-40.0, 1.0)])
def test_idle_and_subzero_inlet_solve(cfg, T_in_C, u):
    out = leakage(T_in_C, 0.036, u, cfg["gpu_tdp_W"], cfg["leakage"])
    assert out["T_j_C"] > T_in_C and out["kappa"] < 1
    assert out["T_j_C"] == pytest.approx(T_in_C + out["P_gpu_W"] * 0.036, abs=E9_ABS_K)
    if u == 0:
        assert out["P_dyn_W"] == 0 and out["P_gpu_W"] == out["P_leak_W"]


def test_low_flow_hot_inlet_is_thermal_runaway(cfg, fluid_40C):
    # Below the V13 grid: 0.3 L/min, u = 1 runs away above T_in ~ 42.2 degC.
    with pytest.raises(ThermalRunawayError, match="thermal runaway"):
        leakage(45.0, _R_total(cfg, fluid_40C, 0.3), 1.0, cfg["gpu_tdp_W"], cfg["leakage"])


def test_no_leakage_feedback_reduces_to_e9(cfg):
    out = leakage(35.0, 0.036, 1.0, cfg["gpu_tdp_W"], {**cfg["leakage"], "f_leak": 0.0})
    assert out["T_j_C"] == pytest.approx(35.0 + cfg["gpu_tdp_W"] * 0.036, rel=1e-12)
    assert out["T_in_runaway_C"] == float("inf")


def test_temperature_independent_leakage_when_beta_is_zero(cfg):
    # beta = 0, f_leak > 0: leakage is constant f*TDP, no feedback (kappa = 0).
    leak, tdp = {**cfg["leakage"], "beta_perK": 0.0}, cfg["gpu_tdp_W"]
    out = leakage(35.0, 0.036, 0.5, tdp, leak)
    P_expected_W = 0.5 * (1 - leak["f_leak"]) * tdp + leak["f_leak"] * tdp
    assert out["P_gpu_W"] == pytest.approx(P_expected_W, rel=1e-12)
    assert out["T_j_C"] == pytest.approx(35.0 + 0.036 * P_expected_W, rel=1e-12)
    assert out["kappa"] == 0 and out["feedback_gain"] == 1


def test_no_convergence_raises(cfg):
    leak = {**cfg["leakage"], "max_iter": 1}
    with pytest.raises(RuntimeError, match="did not converge"):
        leakage(35.0, 0.036, 1.0, cfg["gpu_tdp_W"], leak)


@pytest.mark.parametrize(("R", "u", "tdp"), [(0.0, 1.0, 1400.0), (0.036, -0.1, 1400.0),
                                             (0.036, 1.0, 0.0)])
def test_bad_input_raises(cfg, R, u, tdp):
    with pytest.raises(ValueError, match="need"):
        leakage(35.0, R, u, tdp, cfg["leakage"])


@pytest.mark.parametrize("T_in_C", [math.nan, math.inf, -math.inf])
def test_non_finite_inlet_raises(cfg, T_in_C):
    with pytest.raises(ValueError, match="need finite T_in_C"):
        leakage(T_in_C, 0.036, 1.0, cfg["gpu_tdp_W"], cfg["leakage"])


@pytest.mark.parametrize(("key", "value"), [("f_leak", 1.0), ("f_leak", -0.1),
                                            ("beta_perK", -0.01)])
def test_bad_leakage_parameter_raises(cfg, key, value):
    with pytest.raises(ValueError, match="need"):
        leakage(35.0, 0.036, 1.0, cfg["gpu_tdp_W"], {**cfg["leakage"], key: value})
