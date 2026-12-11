"""Enthalpy bookkeeping (decisions.md D20): h(T), its inverse, the c_p secant, props_mean."""

import numpy as np
import pytest

from dcct.physics.props import (
    PropertyRangeError,
    _table,
    cp_mean,
    enthalpy,
    enthalpy_inv,
    props,
    props_mean,
)

FLUIDS = ("pg25", "water")
T_SAMPLES_C = (0.0, 0.25, 17.3, 35.0, 40.0, 40.123456789, 61.7, 79.99, 80.0)


def _exact_integral(fluid, T_C):
    """∫_0^T c_p dT by trapezoid on the table nodes plus T: exact for linear c_p pieces."""
    table = _table(fluid)
    T_grid = table[:, 0]
    xs = np.append(T_grid[T_grid < T_C], T_C)
    return np.trapezoid(np.interp(xs, T_grid, table[:, 2]), xs)


@pytest.mark.parametrize("fluid", FLUIDS)
@pytest.mark.parametrize("T_C", T_SAMPLES_C)
def test_enthalpy_is_exact_integral_of_interpolated_cp(fluid, T_C):
    assert enthalpy(fluid, T_C) == pytest.approx(_exact_integral(fluid, T_C), rel=1e-12, abs=1e-9)


@pytest.mark.parametrize("fluid", FLUIDS)
def test_enthalpy_derivative_is_cp(fluid):
    T_C, d = 42.3, 1e-4
    slope = (enthalpy(fluid, T_C + d) - enthalpy(fluid, T_C - d)) / (2 * d)
    assert slope == pytest.approx(props(fluid, T_C)["cp"], rel=1e-8)


@pytest.mark.parametrize("fluid", FLUIDS)
@pytest.mark.parametrize("T_C", T_SAMPLES_C + tuple(np.linspace(0.0, 80.0, 161)))
def test_inverse_round_trip(fluid, T_C):
    assert enthalpy_inv(fluid, enthalpy(fluid, T_C)) == pytest.approx(T_C, abs=1e-12)


@pytest.mark.parametrize("fluid", FLUIDS)
def test_enthalpy_strictly_increasing(fluid):
    h = [enthalpy(fluid, T) for T in np.linspace(0.0, 80.0, 1601)]
    assert np.all(np.diff(h) > 0)


@pytest.mark.parametrize("fluid", FLUIDS)
def test_out_of_range_raises_property_range_error(fluid):
    h_max = enthalpy(fluid, 80.0)
    for call in (lambda: enthalpy(fluid, -0.01), lambda: enthalpy(fluid, 80.01),
                 lambda: enthalpy_inv(fluid, -1.0), lambda: enthalpy_inv(fluid, h_max + 1.0),
                 lambda: props(fluid, 80.01)):
        with pytest.raises(PropertyRangeError, match="outside"):
            call()
    assert issubclass(PropertyRangeError, ValueError)  # existing ValueError handlers still work


def test_props_cp_cal_is_point_cp():
    p = props("pg25", 40.0)
    assert p["cp_cal"] == p["cp"]


def test_cp_mean_is_secant_and_symmetric():
    c = cp_mean("pg25", 30.0, 50.0)
    assert c == pytest.approx((enthalpy("pg25", 50.0) - enthalpy("pg25", 30.0)) / 20.0, rel=1e-14)
    assert cp_mean("pg25", 50.0, 30.0) == pytest.approx(c, rel=1e-15)
    assert cp_mean("pg25", 40.0, 40.0) == props("pg25", 40.0)["cp"]


@pytest.mark.parametrize("fluid", ["pg25", "water"])
@pytest.mark.parametrize("T_C", [33.7, 30.0, 0.0, 80.0])
def test_cp_mean_keeps_precision_over_a_few_ulps(fluid, T_C):
    # Code review M1: a zero-heat plate returns T_out = T_in ± 1 ulp; Δh/ΔT then lost all digits
    # (4096 instead of ~3880) and solve_rack divided by zero at u = 0. Inside an interval, at a
    # node (straddling it) and at both table ends, the secant must equal the point c_p.
    point = props(fluid, T_C)["cp"]
    for other in (np.nextafter(T_C, -1.0), np.nextafter(T_C, 99.0), T_C + 1e-9, T_C - 1e-9):
        if 0.0 <= other <= 80.0:
            assert cp_mean(fluid, T_C, other) == pytest.approx(point, rel=1e-10)


@pytest.mark.parametrize(("T_a", "T_b"), [(30.1, 30.4), (29.9, 30.2), (0.0, 80.0), (12.3, 47.9)])
def test_cp_mean_matches_enthalpy_secant(T_a, T_b):
    for fluid in ("pg25", "water"):
        secant = (enthalpy(fluid, T_b) - enthalpy(fluid, T_a)) / (T_b - T_a)
        assert cp_mean(fluid, T_a, T_b) == pytest.approx(secant, rel=1e-12)


def test_props_mean_uses_mean_temperature_and_secant():
    p = props_mean("pg25", 30.0, 50.0)
    mid = props("pg25", 40.0)
    for key in ("rho", "cp", "k", "mu"):
        assert p[key] == mid[key]
    assert p["cp_cal"] == cp_mean("pg25", 30.0, 50.0)


@pytest.mark.parametrize("T_in_C", [30.0, 40.0])
def test_plate_rises_sum_to_cdu_duty(T_in_C):
    # Owner's D20 check: a 20 K loop rise at 30-60 °C split over unequal plate heats. Each
    # plate steps T by h⁻¹(h(T) + Q_k/ṁ); the CDU duty ṁ·c̄p(T_in, T_out)·ΔT must equal ΣQ_k.
    m_dot_kgs = 0.75
    Q_W = (np.array([0.31, 0.17, 0.22, 0.30])
           * m_dot_kgs * cp_mean("pg25", T_in_C, T_in_C + 20) * 20.0)
    T_C = T_in_C
    for q in Q_W:
        T_C = enthalpy_inv("pg25", enthalpy("pg25", T_C) + q / m_dot_kgs)
    duty_W = m_dot_kgs * cp_mean("pg25", T_in_C, T_C) * (T_C - T_in_C)
    assert T_C == pytest.approx(T_in_C + 20.0, abs=1e-9)
    assert duty_W == pytest.approx(Q_W.sum(), rel=1e-12)
