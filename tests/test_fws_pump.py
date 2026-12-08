"""FWS pump (SPEC §5.4; decisions.md D17): sizing at 180 L/min, V8-style affinity check, C7."""

import math

import numpy as np
import pytest

from dcct.physics.config import load_config
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.pump import fws_operating_point, fws_system_dp, pump, size_fws_pump

V_FWS_FRACS = np.round(np.arange(0.4, 1.2001, 0.1), 10)  # SPEC §9 range of V_fws_frac
S_FWS_MIN, S_FWS_MAX = 0.3, 1.0  # SPEC §5.8 C7 (owner, D17)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def sized(cfg):
    return size_fws_pump(cfg)


def frac_op(frac, sized, cfg):
    return fws_operating_point(frac * lpm_to_m3s(cfg["v_fws_design_lpm"]), sized, cfg)


def test_system_curve_passes_through_design_point(cfg):
    V_ref = lpm_to_m3s(cfg["v_fws_design_lpm"])
    assert fws_system_dp(V_ref, cfg) == pytest.approx(150000.0, rel=1e-14)
    assert fws_system_dp(0.0, cfg) == 0.0


def test_size_fws_pump_sizing_point(cfg, sized):
    V_sp = lpm_to_m3s(180.0)
    assert sized["V_design_m3s"] == pytest.approx(V_sp, rel=1e-14)
    assert sized["V_BEP_m3s"] == pytest.approx(V_sp, rel=1e-14)
    assert sized["dp_design_Pa"] == pytest.approx(216000.0, rel=1e-12)
    assert sized["a0_Pa"] == pytest.approx(280800.0, rel=1e-12)
    assert pump(V_sp, 1.0, sized, cfg["pump"])["dp_pump_Pa"] == pytest.approx(216000.0, rel=1e-12)
    runout_lpm = math.sqrt(sized["a0_Pa"] / sized["a2_Pas2m6"]) / lpm_to_m3s(1.0)
    assert runout_lpm == pytest.approx(180.0 * math.sqrt(13.0 / 3.0), rel=1e-12)
    assert runout_lpm == pytest.approx(374.7, rel=1e-4)


def test_size_fws_pump_logs_coefficients(cfg, caplog):
    with caplog.at_level("INFO", logger="dcct.physics.pump"):
        size_fws_pump(cfg)
    assert "size_fws_pump: a0 =" in caplog.text and "a2 =" in caplog.text


def test_power_scales_with_flow_fraction_cubed(cfg, sized):
    # V8-style (owner request): pure-quadratic system => s_fws = V_fws_frac/1.2, η = η_max,
    # W ∝ frac³.
    W_ref = frac_op(1.0, sized, cfg)["W_pump_W"]
    pc = cfg["pump"]
    assert W_ref == pytest.approx(0.0025 * 150000.0 / (pc["eta_max"] * pc["eta_motor_vfd"]),
                                  rel=1e-12)
    assert W_ref == pytest.approx(721.15, abs=0.01)  # η_mot = 0.80 (D18)
    assert frac_op(1.2, sized, cfg)["W_pump_W"] == pytest.approx(1246.15, abs=0.01)
    for frac in V_FWS_FRACS:
        op = frac_op(frac, sized, cfg)
        assert op["eta_pump"] == pytest.approx(cfg["pump"]["eta_max"], rel=1e-12)
        assert op["s_fws"] == pytest.approx(frac / 1.2, rel=1e-14)
        assert op["W_pump_W"] / W_ref == pytest.approx(frac**3, rel=1e-12)
        assert op["dp_pump_Pa"] == pytest.approx(op["dp_sys_Pa"], rel=1e-12)
        assert op["dp_sys_Pa"] == pytest.approx(
            cfg["fws_pump"]["dp_sys_design_Pa"] * frac**2, rel=1e-12)


def test_c7_speed_range_over_sampled_flows(cfg, sized):
    speeds = [frac_op(frac, sized, cfg)["s_fws"] for frac in V_FWS_FRACS]
    assert min(speeds) == pytest.approx(1.0 / 3.0, rel=1e-14)
    assert max(speeds) == pytest.approx(1.0, rel=1e-14)
    assert S_FWS_MIN <= min(speeds) and max(speeds) <= S_FWS_MAX


def test_outside_c7_is_not_an_error(cfg, sized):
    # C7 is a flag (Day 5), not an exception.
    assert frac_op(1.5, sized, cfg)["s_fws"] == pytest.approx(1.25, rel=1e-14)


@pytest.mark.parametrize("V", [0.0, -1e-3, math.nan, math.inf])
def test_operating_point_bad_flow_raises(cfg, sized, V):
    with pytest.raises(ValueError, match="fws_operating_point"):
        fws_operating_point(V, sized, cfg)


@pytest.mark.parametrize("V", [-1e-3, math.nan])
def test_system_dp_bad_flow_raises(cfg, V):
    with pytest.raises(ValueError, match="fws_system_dp"):
        fws_system_dp(V, cfg)
