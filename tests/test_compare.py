"""Scaled output comparison for V9 / V6 (decisions.md D20 item 15)."""

import math

import pytest

from dcct.physics.compare import (
    KELVIN_OFFSET,
    output_scale,
    relative_changes,
    scaled_errors,
)

REF = {"P_total_W": 1e5, "W_chiller_W": 10.0, "W_fan_W": 0.0, "T_coil_out_C": 0.0,
       "V_tcs_lpm": 180.0, "s_fan": 0.0}


def test_scales_by_kind():
    assert output_scale("W_chiller_W", REF) == 1e5
    assert output_scale("T_coil_out_C", REF) == KELVIN_OFFSET
    assert output_scale("V_tcs_lpm", REF) == 180.0


def test_power_near_zero_is_judged_against_p_total():
    test = REF | {"W_chiller_W": 10.0001}
    assert scaled_errors(test, REF, ["W_chiller_W"])["W_chiller_W"] == pytest.approx(1e-9)
    assert relative_changes(test, REF, ["W_chiller_W"])["W_chiller_W"] == pytest.approx(1e-5)


def test_exact_zeros_and_zero_scale():
    assert scaled_errors(REF, REF, ["W_fan_W", "s_fan"]) == {"W_fan_W": 0.0, "s_fan": 0.0}
    assert scaled_errors(REF | {"s_fan": 1e-12}, REF, ["s_fan"])["s_fan"] == math.inf


def test_temperature_at_zero_celsius_uses_kelvin():
    err = scaled_errors(REF | {"T_coil_out_C": 1e-4}, REF, ["T_coil_out_C"])
    assert err["T_coil_out_C"] == pytest.approx(1e-4 / KELVIN_OFFSET)


def test_nan_handling():
    a, b = REF | {"T_coil_out_C": math.nan}, REF | {"T_coil_out_C": math.nan}
    assert scaled_errors(a, b, ["T_coil_out_C"])["T_coil_out_C"] == 0.0
    assert relative_changes(a, b, ["T_coil_out_C"])["T_coil_out_C"] == 0.0
    assert scaled_errors(a, REF, ["T_coil_out_C"])["T_coil_out_C"] == math.inf
    # Code review L4: a NaN on one side must fail a tolerance check, not compare as NaN.
    assert relative_changes(a, REF | {"T_coil_out_C": 1.0}, ["T_coil_out_C"])["T_coil_out_C"] \
        == math.inf
