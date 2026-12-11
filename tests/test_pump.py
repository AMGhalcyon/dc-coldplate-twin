"""Pump (SPEC §5.4): sizing from the design point, efficiency, operating point, V8 affinity laws."""

import copy
import math

import numpy as np
import pytest

from dcct.physics.config import load_config
from dcct.physics.hydraulics import LPM_PER_M3S, lpm_to_m3s, system_dp
from dcct.physics.props import props
from dcct.physics.pump import pump, pump_operating_point, size_pump

FLOW_REL_TOL = 1e-9
SPEEDS = np.round(np.arange(0.3, 1.0001, 0.1), 10)
V8_REL_TOL = 5e-3  # SPEC §8 V8 criterion (0.5 %)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def sized(cfg, fluids_40C):
    return size_pump(cfg, fluids_40C)


def test_size_pump_design_point(cfg, fluids_40C, sized):
    assert sized["Q_design_W"] == 120000
    assert sized["V_design_m3s"] == pytest.approx(lpm_to_m3s(240.0), rel=1e-14)
    dp_design = system_dp(sized["V_design_m3s"], cfg, fluids_40C)["dp_total_Pa"]
    assert sized["dp_design_Pa"] == dp_design
    shutoff = pump(0.0, 1.0, sized, cfg["pump"])["dp_pump_Pa"]
    assert shutoff == pytest.approx(cfg["pump"]["shutoff_ratio"] * dp_design, rel=1e-14)
    on_curve = pump(sized["V_design_m3s"], 1.0, sized, cfg["pump"])["dp_pump_Pa"]
    assert on_curve == pytest.approx(dp_design, rel=1e-12)


def test_size_pump_logs_coefficients(cfg, fluids_40C, caplog):
    with caplog.at_level("INFO", logger="dcct.physics.pump"):
        size_pump(cfg, fluids_40C)
    assert "a0 =" in caplog.text and "a2 =" in caplog.text


def test_full_speed_operating_point_is_design_flow(cfg, fluids_40C, sized):
    op = pump_operating_point(1.0, sized, cfg, fluids_40C)
    assert op["V_tcs_m3s"] == pytest.approx(sized["V_design_m3s"], rel=FLOW_REL_TOL)
    assert op["eta_pump"] == pytest.approx(cfg["pump"]["eta_max"], rel=1e-9)


def test_operating_point_balances_and_rises_with_speed(cfg, fluids_40C, sized):
    flows = []
    for s in SPEEDS:
        op = pump_operating_point(s, sized, cfg, fluids_40C)
        assert op["residual_Pa"] < 1e-6
        assert op["dp_pump_Pa"] == pytest.approx(op["dp_total_Pa"], rel=1e-9)
        assert 0 < op["V_tcs_m3s"] < op["V_upper_m3s"]
        flows.append(op["V_tcs_m3s"])
    assert np.all(np.diff(flows) > 0)


def test_efficiency_peak_and_clip(cfg, sized):
    pc = cfg["pump"]
    for s in (0.4, 1.0):
        assert pump(s * sized["V_BEP_m3s"], s, sized, pc)["eta_pump"] == pc["eta_max"]
    assert pump(0.0, 1.0, sized, pc)["eta_pump"] == pc["eta_min"]
    out = pump(sized["V_BEP_m3s"], 1.0, sized, pc)
    assert out["W_pump_W"] == pytest.approx(
        sized["V_BEP_m3s"] * out["dp_pump_Pa"] / (pc["eta_max"] * pc["eta_motor_vfd"]), rel=1e-14)


@pytest.mark.parametrize(("V", "s"), [(1e-3, 0.0), (1e-3, -0.5), (-1e-3, 1.0)])
def test_pump_bad_input_raises(cfg, sized, V, s):
    with pytest.raises(ValueError, match="pump"):
        pump(V, s, sized, cfg["pump"])


@pytest.mark.parametrize("s", [0.0, math.inf, math.nan])
def test_operating_point_bad_speed_raises(cfg, fluids_40C, sized, s):
    with pytest.raises(ValueError, match="s must be > 0"):
        pump_operating_point(s, sized, cfg, fluids_40C)


@pytest.mark.parametrize("ratio", [1.0, 0.9])
def test_size_pump_rejects_shutoff_ratio_not_above_one(cfg, fluids_40C, ratio):
    c = copy.deepcopy(cfg)
    c["pump"]["shutoff_ratio"] = ratio
    with pytest.raises(ValueError, match="shutoff_ratio"):
        size_pump(c, fluids_40C)


def test_golden_sizing_and_operating_points(cfg, fluids_40C, sized):
    # D15 / physics.md §5.4 numbers, reproduced independently (hand calc and review B).
    assert sized["a0_Pa"] == pytest.approx(200095.4, rel=1e-6)
    assert sized["a2_Pas2m6"] == pytest.approx(2.88599e9, rel=1e-5)
    V_lpm = pump_operating_point(0.3, sized, cfg, fluids_40C)["V_tcs_m3s"] * LPM_PER_M3S
    assert V_lpm == pytest.approx(66.653, rel=1e-5)
    c2 = copy.deepcopy(cfg)
    c2["gpus_in_series"] = 2
    V2_lpm = pump_operating_point(1.0, sized, c2, fluids_40C)["V_tcs_m3s"] * LPM_PER_M3S
    assert V2_lpm == pytest.approx(224.239, rel=1e-5)


def test_operating_point_endpoint_error_propagates(cfg, fluids_40C, sized):
    c = copy.deepcopy(cfg)
    c["plate"]["Re_turbulent_min"] = 1.0
    with pytest.raises(ValueError, match="turbulent"):
        pump_operating_point(0.5, sized, c, fluids_40C)


@pytest.mark.parametrize("gpus_in_series", [1, 2])
def test_hot_full_speed_does_not_trip_turbulence_guard(cfg, sized, gpus_in_series):
    # D15 tight bracket: at 80 °C a wide [0, run-out] bracket sends > 3000 Re through the CPU
    # branch at trial points; the plate-free upper end keeps trial flows laminar.
    hot = props("pg25", 80.0)
    fluids = {"sup": hot, "tcs": hot, "gpu": [hot, hot], "cpu": [hot, hot]}
    c = copy.deepcopy(cfg)
    c["gpus_in_series"] = gpus_in_series
    op = pump_operating_point(1.0, sized, c, fluids)
    assert op["residual_Pa"] < 1e-6


def test_operating_point_no_convergence_raises(cfg, fluids_40C, sized):
    c = copy.deepcopy(cfg)
    c["hydraulics"]["max_iter"] = 1
    with pytest.raises(RuntimeError, match="did not converge"):
        pump_operating_point(0.5, sized, c, fluids_40C)


def test_v8_affinity_power_scales_with_speed_cubed(cfg, fluids_40C):
    # V8: pure-quadratic system (quadratic plates, CDU HX n = 2) => V ∝ s, Δp ∝ s², W ∝ s³.
    c = copy.deepcopy(cfg)
    c["hydraulics"]["plate_dp_model"] = "quadratic"
    c["hydraulics"]["cdu_hx_tcs"]["n"] = 2.0
    pp = size_pump(c, fluids_40C)
    W_full = pump_operating_point(1.0, pp, c, fluids_40C)["W_pump_W"]
    for s in SPEEDS:
        W = pump_operating_point(s, pp, c, fluids_40C)["W_pump_W"]
        assert W / W_full == pytest.approx(s**3, rel=V8_REL_TOL)
        assert W / W_full == pytest.approx(s**3, rel=1e-8)  # exact up to solver tolerance


def test_physical_system_breaks_affinity(cfg, fluids_40C, sized):
    # Laminar plates make the system curve partly linear in V, so V(s) is not ∝ s (SPEC §18 Q5).
    op = pump_operating_point(0.3, sized, cfg, fluids_40C)
    assert op["V_tcs_m3s"] < 0.3 * sized["V_design_m3s"]
