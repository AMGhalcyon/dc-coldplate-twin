"""Chiller Carnot-fraction model (SPEC §5.6, Appendix A; V12 cross-check)."""

import copy

import pytest

from dcct.physics.chiller import KELVIN_OFFSET, chiller
from dcct.physics.config import load_config


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def test_cop_matches_appendix_a(cfg):
    assert chiller(1000.0, 18.0, 35.0, cfg)["COP"] == pytest.approx(4.47, rel=1e-3)
    assert chiller(1000.0, 19.0, 35.0, cfg)["COP"] == pytest.approx(4.63, rel=1e-3)


def test_power_falls_about_3_46_percent_per_kelvin(cfg):
    w18 = chiller(1000.0, 18.0, 35.0, cfg)["W_chiller_W"]
    w19 = chiller(1000.0, 19.0, 35.0, cfg)["W_chiller_W"]
    assert w19 / w18 - 1 == pytest.approx(-0.0346, abs=5e-5)


@pytest.mark.parametrize(("T_set_C", "T_amb_C"), [(18.0, 35.0), (25.0, 40.0), (15.0, 30.0)])
def test_setpoint_sensitivity_is_inverse_evap_temperature_plus_inverse_lift(cfg, T_set_C, T_amb_C):
    # V12: at fixed duty W ∝ T_cond/T_evap − 1, so −d ln W/dT_set = 1/T_evap + 1/lift (η_II drops).
    ch, h_K = cfg["chiller"], 0.5
    T_evap_K = T_set_C - ch["dT_evap_K"] + KELVIN_OFFSET
    lift_K = T_amb_C + ch["dT_cond_K"] + KELVIN_OFFSET - T_evap_K
    runs = {d: chiller(1000.0, T_set_C + d, T_amb_C, cfg) for d in (-h_K, 0.0, h_K)}
    assert not any(r["lift_clipped"] for r in runs.values())  # the closed form needs no clip
    w = {d: r["W_chiller_W"] for d, r in runs.items()}
    measured = -(w[h_K] - w[-h_K]) / (2 * h_K * w[0.0])
    assert measured == pytest.approx(1 / T_evap_K + 1 / lift_K, rel=1e-4)


def test_low_lift_is_clipped_and_flagged_only_when_running(cfg):
    # T_cond − T_evap = (0 + 10) − (30 − 5) < 3 K.
    running = chiller(1000.0, 30.0, 0.0, cfg)
    assert running["lift_K"] == cfg["chiller"]["min_lift_K"] and running["lift_clipped"]
    idle = chiller(0.0, 30.0, 0.0, cfg)
    assert idle["W_chiller_W"] == 0.0 and not idle["lift_clipped"]


def test_negative_duty_raises(cfg):
    c = copy.deepcopy(cfg)
    with pytest.raises(ValueError, match="chiller"):
        chiller(-1.0, 18.0, 35.0, c)
