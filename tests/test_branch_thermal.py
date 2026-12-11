"""branch_thermal (E9 series rule, §5.3): series plates, energy balance, CPU branch, runaway."""

import math

import pytest

from dcct.physics.branch_thermal import branch_thermal
from dcct.physics.config import load_config
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.leakage import ThermalRunawayError, leakage
from dcct.physics.plate_thermal import plate_thermal
from dcct.physics.props import enthalpy, props

V_2LPM = lpm_to_m3s(2.0)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def test_single_gpu_plate_equals_leakage(cfg, fluids_40C):
    out = branch_thermal(35.0, V_2LPM, 1, "gpu", 1.0, cfg, fluids_40C["gpu"])
    R = plate_thermal(cfg["plate"], fluids_40C["gpu"][0], V_2LPM)["R_total_KW"]
    lk = leakage(35.0, R, 1.0, cfg["gpu_tdp_W"], cfg["leakage"])
    assert out["T_j_C"] == [lk["T_j_C"]]
    assert out["Q_W"] == [lk["P_gpu_W"]]
    assert out["T_j_C"][0] == pytest.approx(85.29, rel=1e-3)  # Appendix A leakage point


def test_series_gpu_plates_see_preheated_coolant(cfg, fluids_40C):
    out = branch_thermal(35.0, V_2LPM, 2, "gpu", 1.0, cfg, fluids_40C["gpu"])
    assert out["T_in_C"][1] == out["T_out_C"][0]
    assert out["T_j_C"][1] > out["T_j_C"][0]
    assert out["Q_W"][1] > out["Q_W"][0]  # hotter junction, more leakage
    assert out["T_out_branch_C"] == out["T_out_C"][1]
    # Equal properties: the mass-flow rescaling V·(ρ_1/ρ_2) is exactly V (bit for bit).
    R = plate_thermal(cfg["plate"], fluids_40C["gpu"][1], V_2LPM)["R_total_KW"]
    lk = leakage(out["T_in_C"][1], R, 1.0, cfg["gpu_tdp_W"], cfg["leakage"])
    assert out["Q_W"][1] == lk["P_gpu_W"]


def _h(T_C):
    return enthalpy("pg25", T_C)


@pytest.mark.parametrize("kind", ["gpu", "cpu"])
def test_branch_energy_balance(cfg, fluids_40C, kind):
    # Enthalpy balance (D20): ΣQ = ṁ·(h(T_out) − h(T_in)), to round-off.
    fluid = fluids_40C[kind][0]
    out = branch_thermal(30.0, V_2LPM, 2, kind, 0.7, cfg, fluids_40C[kind])
    m_dot_kgs = fluid["rho"] * V_2LPM
    assert out["Q_branch_W"] == pytest.approx(
        m_dot_kgs * (_h(out["T_out_branch_C"]) - _h(30.0)), rel=1e-12)


@pytest.mark.parametrize("kind", ["gpu", "cpu"])
def test_series_plates_conserve_mass_with_mixed_fluids(cfg, kind):
    # Per-position properties differ (Day 5 lagged update): ṁ = ρ_1·V is the same at every
    # plate (D15), and each plate's enthalpy rise is Q_k/ṁ (D20).
    fluids = [props("pg25", 30.0), props("pg25", 60.0)]
    out = branch_thermal(30.0, V_2LPM, 2, kind, 0.7, cfg, fluids)
    m_dot_kgs = fluids[0]["rho"] * V_2LPM
    for k in range(2):
        dh = _h(out["T_out_C"][k]) - _h(out["T_in_C"][k])
        assert out["Q_W"][k] == pytest.approx(m_dot_kgs * dh, rel=1e-12)


@pytest.mark.parametrize(("T_in_C", "u"), [(math.nan, 0.5), (math.inf, 0.5), (30.0, math.inf),
                                           (30.0, math.nan)])
def test_cpu_branch_rejects_non_finite_input(cfg, fluids_40C, T_in_C, u):
    with pytest.raises(ValueError, match="branch_thermal"):
        branch_thermal(T_in_C, V_2LPM, 2, "cpu", u, cfg, fluids_40C["cpu"])


def test_cpu_branch_caloric_rise(cfg, fluids_40C):
    fluid = fluids_40C["cpu"][0]
    out = branch_thermal(30.0, V_2LPM, 2, "cpu", 0.5, cfg, fluids_40C["cpu"])
    dh = 2 * 0.5 * cfg["cpu_power_W"] / (fluid["rho"] * V_2LPM)
    # The rise follows the table's c_p at the actual 30-32 °C, not the fixture's c_p at 40 °C
    # (D20); in solve_rack the lagged fluids sit at the plate's own temperatures.
    assert _h(out["T_out_branch_C"]) - _h(30.0) == pytest.approx(dh, rel=1e-12)
    assert all(math.isnan(v) for v in out["T_j_C"] + out["kappa"])


def test_gpu_runaway_propagates(cfg, fluids_40C):
    # 0.3 L/min, T_in 45 °C, u = 1 runs away (decisions.md D11).
    with pytest.raises(ThermalRunawayError):
        branch_thermal(45.0, lpm_to_m3s(0.3), 1, "gpu", 1.0, cfg, fluids_40C["gpu"])


@pytest.mark.parametrize(("n_series", "kind", "u"),
                         [(1, "fpga", 1.0), (0, "gpu", 1.0), (3, "gpu", 1.0), (1, "cpu", -0.1)])
def test_bad_input_raises(cfg, fluids_40C, n_series, kind, u):
    with pytest.raises(ValueError, match="branch_thermal"):
        branch_thermal(30.0, V_2LPM, n_series, kind, u, cfg, fluids_40C["gpu"])
