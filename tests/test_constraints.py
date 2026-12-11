"""Constraint flags C1–C7 and the Magnus dew point (SPEC §5.8, Appendix A)."""

import pytest

from dcct.physics.config import load_config
from dcct.physics.constraints import constraints, dew_point

OK_STATE = {"T_j_max": 85.0, "T_tcs_sup": 35.0, "T_tcs_ret": 45.0, "T_fws_set": 32.0,
            "RH_room": 0.5, "v_manifold_ret_ms": 1.5, "all_laminar": True, "s_tcs": 0.76,
            "s_fws": 0.83, "s_fan": 0.5, "w_class": "W32"}


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def test_dew_point_matches_appendix_a(cfg):
    assert dew_point(24.0, 0.5, cfg) == pytest.approx(12.93, abs=5e-3)


@pytest.mark.parametrize("RH", [0.0, 1.01, float("nan")])
def test_dew_point_bad_rh_raises(cfg, RH):
    with pytest.raises(ValueError, match="dew_point"):
        dew_point(24.0, RH, cfg)


def test_feasible_state_has_no_flags(cfg):
    out = constraints(OK_STATE, cfg)
    assert not any(out[f"C{i}"] for i in range(1, 8))


@pytest.mark.parametrize(("flag", "key", "ok", "bad"), [
    ("C1", "T_j_max", 90.0, 90.001),
    ("C2", "T_tcs_sup", 14.94, 14.92),        # T_dew 12.93 + 2 K
    ("C3", "T_fws_set", 32.0, 32.001),        # W32
    ("C4", "T_tcs_ret", 65.0, 65.001),
    ("C5", "v_manifold_ret_ms", 2.0, 2.001),
    ("C6", "all_laminar", True, False),
    ("C7", "s_tcs", 0.3, 0.299),
    ("C7", "s_fws", 1.0, 1.001),
    ("C7", "s_fan", 0.1, 0.099),
])
def test_each_flag_trips_at_its_limit(cfg, flag, key, ok, bad):
    assert not constraints(OK_STATE | {key: ok}, cfg)[flag]
    assert constraints(OK_STATE | {key: bad}, cfg)[flag]


def test_fans_off_is_not_a_c7_violation(cfg):
    assert not constraints(OK_STATE | {"s_fan": 0.0}, cfg)["C7"]


def test_w_class_selects_the_limit(cfg):
    assert not constraints(OK_STATE | {"T_fws_set": 40.0, "w_class": "W40"}, cfg)["C3"]
    with pytest.raises(ValueError, match="w_class"):
        constraints(OK_STATE | {"w_class": "W99"}, cfg)
