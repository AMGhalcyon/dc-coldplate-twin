"""Chiller Carnot-fraction model (SPEC §5.6, Appendix A; V12 cross-check)."""

import copy

import pytest

from dcct.physics.chiller import chiller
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
