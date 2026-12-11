"""Dry cooler ε-NTU, sizing (Appendix A) and FWS dispatch modes (SPEC §5.6; D20, D22)."""

import copy
import math

import pytest

from dcct.physics.chiller import chiller
from dcct.physics.config import load_config
from dcct.physics.drycooler import (
    dispatch_fws,
    drycooler,
    eps_crossflow_unmixed,
    size_drycooler,
)
from dcct.physics.props import cp_mean, enthalpy

M_FWS = 2.488  # kg/s, about 150 L/min of water


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def sized(cfg):
    return size_drycooler(cfg)


@pytest.mark.parametrize("NTU", [0.1, 1.0, 1.782, 10.0])
def test_cr_to_zero_is_one_minus_exp(NTU):
    assert eps_crossflow_unmixed(NTU, 1e-12) == pytest.approx(1 - math.exp(-NTU), rel=1e-5)
    assert eps_crossflow_unmixed(NTU, 0.0) == 1 - math.exp(-NTU)


@pytest.mark.parametrize(("NTU", "C_r"), [(-0.1, 0.5), (1.0, 1.5), (math.nan, 0.5)])
def test_eps_bad_input_raises(NTU, C_r):
    with pytest.raises(ValueError, match="eps_crossflow_unmixed"):
        eps_crossflow_unmixed(NTU, C_r)


def test_size_drycooler_reproduces_appendix_a(sized):
    # Appendix A: C_air 12.00 kW/K, C_r 0.867, ε 0.622, NTU 1.782, UA ≈ 18.5 kW/K. Its
    # C_w = 10.41 kW/K is a rounding slip: water at 30 °C gives 10.404 (C_r 0.867 needs it).
    assert sized["C_air_rated_WK"] == pytest.approx(12000, rel=1e-12)
    assert sized["C_w_WK"] == pytest.approx(10404, rel=1e-4)
    assert sized["C_r"] == pytest.approx(0.867, rel=1e-3)
    assert sized["eps"] == pytest.approx(0.622, rel=1e-3)
    assert sized["NTU"] == pytest.approx(1.782, rel=1e-3)
    assert round(sized["UA_rated_WK"] / 1000, 1) == 18.5  # given to 3 significant figures
    assert sized["T_w_in_C"] == pytest.approx(43.53, rel=1e-3)
    assert sized["W_fan_rated_W"] == pytest.approx(3000, rel=1e-12)


def test_rated_point_returns_design_duty(sized, cfg):
    out = drycooler(1.0, sized["T_w_in_C"], sized["T_air_in_C"], sized["C_w_WK"], sized, cfg)
    assert out["Q_W"] == pytest.approx(120000, rel=1e-9)
    assert out["W_fan_W"] == sized["W_fan_rated_W"]


def test_fan_laws(sized, cfg):
    out = drycooler(0.5, 40.0, 20.0, 1e4, sized, cfg)
    assert out["UA_WK"] == pytest.approx(sized["UA_rated_WK"] * 0.5**0.6, rel=1e-14)
    assert out["C_air_WK"] == pytest.approx(sized["C_air_rated_WK"] * 0.5, rel=1e-14)
    assert out["W_fan_W"] == pytest.approx(sized["W_fan_rated_W"] * 0.125, rel=1e-14)


def _closes(out, T_in_C, T_set_C):
    load = M_FWS * (enthalpy("water", T_in_C) - enthalpy("water", T_set_C))
    assert out["Q_dc_W"] + out["Q_trim_W"] == pytest.approx(load, rel=1e-12)


def test_free_mode_finds_minimum_fan_speed(sized, cfg):
    out = dispatch_fws(40.0, 30.0, 15.0, M_FWS, sized, cfg)
    assert out["mode"] == "free" and out["Q_trim_W"] == 0.0 and out["bypass_frac"] == 1.0
    assert 0.1 < out["s_fan"] < 1.0
    assert out["T_dc_out_C"] == out["T_coil_out_C"] == 30.0
    _closes(out, 40.0, 30.0)
    # Minimum speed: 1 % slower no longer meets the load.
    C_w = M_FWS * cp_mean("water", 30.0, 40.0)
    assert drycooler(out["s_fan"] * 0.99, 40.0, 15.0, C_w, sized, cfg)["Q_W"] < out["Q_dc_W"]


def test_partial_mode_full_fan_plus_trim(sized, cfg):
    out = dispatch_fws(40.0, 30.0, 32.0, M_FWS, sized, cfg)  # T_amb above setpoint
    assert out["mode"] == "partial" and out["s_fan"] == 1.0
    assert 30.0 < out["T_dc_out_C"] < 40.0 and out["Q_trim_W"] > 0
    _closes(out, 40.0, 30.0)
    # The outlet satisfies the coil model at full fan with the secant c_p (D20).
    C_w = M_FWS * (enthalpy("water", 40.0) - enthalpy("water", out["T_dc_out_C"])) \
        / (40.0 - out["T_dc_out_C"])
    assert drycooler(1.0, 40.0, 32.0, C_w, sized, cfg)["Q_W"] == \
        pytest.approx(out["Q_dc_W"], rel=1e-9)


def test_chiller_mode_when_ambient_is_hotter_than_inlet(sized, cfg):
    out = dispatch_fws(40.0, 30.0, 40.0, M_FWS, sized, cfg)
    assert out["mode"] == "chiller" and out["s_fan"] == 0.0 and out["W_fan_W"] == 0.0
    assert out["Q_dc_W"] == 0.0 and math.isnan(out["T_coil_out_C"])
    assert not out["coil_freeze_risk"]
    _closes(out, 40.0, 30.0)


def _p_cool(out, T_amb, cfg):
    return out["W_fan_W"] + chiller(out["Q_trim_W"], 30.0, T_amb, cfg)["W_chiller_W"]


def test_d22_chiller_only_when_cheaper_than_full_fan_plus_trim(sized, cfg):
    # Air 0.5 K below the inlet: the full fan removes little heat for its rated power (D22).
    out = dispatch_fws(40.0, 30.0, 39.5, M_FWS, sized, cfg)
    assert out["mode"] == "chiller" and out["W_fan_W"] == 0.0 and out["Q_dc_W"] == 0.0
    _closes(out, 40.0, 30.0)


def test_d22_cooling_power_is_continuous_across_the_switch(sized, cfg):
    lo, hi = 32.0, 39.5  # partial at lo, chiller at hi
    assert dispatch_fws(40.0, 30.0, lo, M_FWS, sized, cfg)["mode"] == "partial"
    for _ in range(50):
        mid = (lo + hi) / 2
        if dispatch_fws(40.0, 30.0, mid, M_FWS, sized, cfg)["mode"] == "partial":
            lo = mid
        else:
            hi = mid
    a = dispatch_fws(40.0, 30.0, lo, M_FWS, sized, cfg)
    b = dispatch_fws(40.0, 30.0, hi, M_FWS, sized, cfg)
    assert (a["mode"], b["mode"]) == ("partial", "chiller")
    assert a["W_fan_W"] > 0  # the fans run up to the switch ...
    assert _p_cool(a, lo, cfg) == pytest.approx(_p_cool(b, hi, cfg), abs=1e-6)  # ... at no step


def test_bypass_at_minimum_fan_holds_setpoint(sized, cfg):
    # Low load, cold air: s_fan = 0.1 overcools, the bypass mixes back to T_set (D20).
    out = dispatch_fws(31.0, 30.0, 5.0, M_FWS, sized, cfg)
    assert out["mode"] == "free" and out["s_fan"] == 0.1
    assert 0 < out["bypass_frac"] < 1 and out["T_dc_out_C"] == 30.0
    assert out["T_coil_out_C"] < 30.0 and not out["coil_freeze_risk"]
    _closes(out, 31.0, 30.0)


def test_freeze_risk_is_flagged_not_raised(sized, cfg):
    out = dispatch_fws(30.5, 30.0, -10.0, M_FWS, sized, cfg)
    assert out["bypass_frac"] < 0.1
    assert out["T_coil_out_C"] <= 0.0 and out["coil_freeze_risk"]


@pytest.mark.parametrize(("T_in", "m"), [(30.0, M_FWS), (29.0, M_FWS), (40.0, 0.0)])
def test_dispatch_bad_input_raises(sized, cfg, T_in, m):
    with pytest.raises(ValueError, match="dispatch_fws"):
        dispatch_fws(T_in, 30.0, 15.0, m, sized, cfg)


def test_drycooler_bad_input_raises(sized, cfg):
    with pytest.raises(ValueError, match="drycooler"):
        drycooler(0.0, 40.0, 20.0, 1e4, sized, cfg)


def test_size_unreachable_eps_raises(cfg):
    c = copy.deepcopy(cfg)
    c["drycooler"]["NTU_max"] = 0.5
    with pytest.raises(ValueError, match="not reachable"):
        size_drycooler(c)


def test_brent_no_convergence_raises(sized, cfg):
    c = copy.deepcopy(cfg)
    c["drycooler"]["max_iter"] = 1
    with pytest.raises(RuntimeError, match="did not converge"):
        dispatch_fws(40.0, 30.0, 15.0, M_FWS, sized, c)
