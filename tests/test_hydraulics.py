"""Hydraulics (SPEC §5.4): component power law, plate Δp, hand-checkable tray flow splits."""

import copy
import math

import pytest

from dcct.physics.coldplate import coldplate
from dcct.physics.config import load_config
from dcct.physics.hydraulics import (
    branch_network,
    component_dp,
    lpm_to_m3s,
    plate_dp,
    rack_components_dp,
    system_dp,
)
from dcct.physics.props import props

SPLIT_REL_TOL = 1e-9
V_TRAY_M3S = lpm_to_m3s(13.0)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _with(cfg, **changes):
    """Deep copy of cfg with dotted-path overrides, e.g. ``**{"plate.K_plate": 0}``."""
    new = copy.deepcopy(cfg)
    for path, value in changes.items():
        *parents, leaf = path.split(".")
        node = new
        for key in parents:
            node = node[key]
        node[leaf] = value
    return new


def test_lpm_to_m3s():
    assert lpm_to_m3s(60000.0) == 1.0


def test_component_dp_power_law():
    comp = {"dp_ref_Pa": 40000.0, "V_ref_lpm": 180.0, "n": 1.8, "m": 0.0}
    V_ref = lpm_to_m3s(180.0)
    rho = (1000.0, 1000.0)
    assert component_dp(V_ref, comp, 1e-3, 2e-3, *rho) == pytest.approx(40000.0, rel=1e-14)
    assert component_dp(2 * V_ref, comp, 1e-3, 1e-3, *rho) == pytest.approx(
        40000.0 * 2**1.8, rel=1e-14)
    assert component_dp(0.0, comp, 1e-3, 1e-3, *rho) == 0.0
    viscous = comp | {"m": 1.0}
    assert component_dp(V_ref, viscous, 2e-3, 1e-3, *rho) == pytest.approx(80000.0, rel=1e-14)
    with pytest.raises(ValueError, match="V_m3s"):
        component_dp(-1e-6, comp, 1e-3, 1e-3, *rho)


def test_component_dp_density_factor():
    # (ρ/ρ_ref)^(1−m), D19: full power for form losses, none at the laminar limit.
    V_ref = lpm_to_m3s(180.0)
    comp = {"dp_ref_Pa": 40000.0, "V_ref_lpm": 180.0, "n": 2.0, "m": 0.0}
    assert component_dp(V_ref, comp, 1e-3, 1e-3, 1100.0, 1000.0) == pytest.approx(
        44000.0, rel=1e-14)
    hx = comp | {"n": 1.8, "m": 0.2}
    assert component_dp(V_ref, hx, 1e-3, 1e-3, 2000.0, 1000.0) == pytest.approx(
        40000.0 * 2**0.8, rel=1e-14)
    laminar = comp | {"n": 1.0, "m": 1.0}
    assert component_dp(V_ref, laminar, 1e-3, 1e-3, 2000.0, 1000.0) == pytest.approx(
        40000.0, rel=1e-14)


@pytest.mark.parametrize("name", ["tray_piping", "manifolds", "cdu_hx_tcs", "filter"])
def test_component_exponents_are_dimensionally_consistent(cfg, name):
    # Fixed geometry: Δp = ρv²·F(Re), Re ∝ V/μ  =>  local exponents satisfy n + m = 2 (D18).
    comp = cfg["hydraulics"][name]
    assert comp["n"] + comp["m"] == pytest.approx(2.0, abs=1e-12)


def test_plate_dp_models(cfg, fluids_40C):
    fluid, plate, hyd = fluids_40C["tcs"], cfg["plate"], cfg["hydraulics"]
    V = lpm_to_m3s(3.0)
    assert plate_dp(plate, fluid, V, hyd) == coldplate(plate, fluid, V)["dp_plate_Pa"]
    assert plate_dp(plate, fluid, 0.0, hyd) == 0.0
    quad = hyd | {"plate_dp_model": "quadratic"}
    dp_ref = coldplate(plate, fluid, lpm_to_m3s(2.0))["dp_plate_Pa"]
    assert plate_dp(plate, fluid, lpm_to_m3s(2.0), quad) == pytest.approx(dp_ref, rel=1e-14)
    assert plate_dp(plate, fluid, lpm_to_m3s(4.0), quad) == pytest.approx(4 * dp_ref, rel=1e-14)
    with pytest.raises(ValueError, match="plate_dp_model"):
        plate_dp(plate, fluid, V, hyd | {"plate_dp_model": "cubic"})
    with pytest.raises(ValueError, match="V_m3s"):
        plate_dp(plate, fluid, -V, hyd)


def _check_split(out, V_tray, x_expected, y_expected):
    assert out["V_gpu_branch_m3s"] == pytest.approx(x_expected, rel=SPLIT_REL_TOL)
    assert out["V_cpu_branch_m3s"] == pytest.approx(y_expected, rel=SPLIT_REL_TOL)
    total = out["n_gpu_branches"] * out["V_gpu_branch_m3s"] + out["V_cpu_branch_m3s"]
    assert total == pytest.approx(V_tray, rel=1e-14)


def test_split_linear_plates_is_hand_checkable(cfg, fluids_40C):
    # K_plate = 0: laminar channel Δp = a·V. 4 GPU branches (1 plate) vs 1 CPU branch of 2
    # plates: a·x = 2a·y and 4x + y = V  =>  x = V/4.5, y = x/2.
    out = branch_network(V_TRAY_M3S, _with(cfg, **{"plate.K_plate": 0.0}), fluids_40C)
    x = V_TRAY_M3S / 4.5
    _check_split(out, V_TRAY_M3S, x, x / 2)


def test_split_quadratic_plates_is_hand_checkable(cfg, fluids_40C):
    # Δp = b·V²: b·x² = 2b·y²  =>  y = x/√2, x = V/(4 + 1/√2).
    c = _with(cfg, **{"hydraulics.plate_dp_model": "quadratic"})
    out = branch_network(V_TRAY_M3S, c, fluids_40C)
    x = V_TRAY_M3S / (4 + 1 / math.sqrt(2))
    _check_split(out, V_TRAY_M3S, x, x / math.sqrt(2))


def test_split_topology_2_branches_are_identical(cfg, fluids_40C):
    # gpus_in_series = 2: two GPU branches of 2 plates, CPU branch of 2 plates, same plates
    # and fluid  =>  all three branches carry V/3, whatever the plate Δp law.
    out = branch_network(V_TRAY_M3S, _with(cfg, gpus_in_series=2), fluids_40C)
    assert out["n_gpu_branches"] == 2
    _check_split(out, V_TRAY_M3S, V_TRAY_M3S / 3, V_TRAY_M3S / 3)


def test_split_physical_has_equal_branch_dp(cfg, fluids_40C):
    out = branch_network(V_TRAY_M3S, cfg, fluids_40C)
    fluid, plate, hyd = fluids_40C["tcs"], cfg["plate"], cfg["hydraulics"]
    dp_cpu = 2 * plate_dp(plate, fluid, out["V_cpu_branch_m3s"], hyd)
    assert out["dp_branch_Pa"] == pytest.approx(dp_cpu, rel=1e-9)
    assert out["residual_Pa"] < 1e-6
    # Mixed linear + quadratic plate law: x/y lies between √2 and 2, so x = V/(4 + y/x) lies
    # between the quadratic and linear splits.
    assert V_TRAY_M3S / (4 + 1 / math.sqrt(2)) < out["V_gpu_branch_m3s"] < V_TRAY_M3S / 4.5


def _linear_coeff(cfg, fluid):
    """a in Δp = a·V for a plate with K_plate = 0 (exact: laminar channel term only)."""
    V = lpm_to_m3s(1.0)
    return plate_dp(cfg["plate"], fluid, V, cfg["hydraulics"]) / V


def _branch_coeff(cfg, fluid_list, n, rho_sup):
    """Σ_k a_k·ρ_sup/ρ_k: branch flows are measured at the tray-inlet density (D15, D20)."""
    return sum(_linear_coeff(cfg, f) * rho_sup / f["rho"] for f in fluid_list[:n])


@pytest.mark.parametrize("gpus_in_series", [1, 2])
def test_split_mixed_fluids_is_hand_checkable(cfg, gpus_in_series):
    # Every series position has its own fluid (Day 5 lagged properties); x, y are measured at
    # the tray-inlet density ρ_sup, so n_br·x + y = V conserves mass (D20). K_plate = 0, so
    # x·A_gpu = y·A_cpu and n_br·x + y = V  =>  x = V/(n_br + A_gpu/A_cpu).
    c = _with(cfg, **{"plate.K_plate": 0.0, "gpus_in_series": gpus_in_series})
    fluids = {"sup": props("pg25", 25.0), "tcs": props("pg25", 40.0),
              "gpu": [props("pg25", 30.0), props("pg25", 50.0)],
              "cpu": [props("pg25", 40.0), props("pg25", 70.0)]}
    out = branch_network(V_TRAY_M3S, c, fluids)
    n_br = cfg["gpus_per_tray"] // gpus_in_series
    rho_sup = fluids["sup"]["rho"]
    A_gpu = _branch_coeff(c, fluids["gpu"], gpus_in_series, rho_sup)
    A_cpu = _branch_coeff(c, fluids["cpu"], cfg["cpus_per_tray"], rho_sup)
    x = V_TRAY_M3S / (n_br + A_gpu / A_cpu)
    _check_split(out, V_TRAY_M3S, x, x * A_gpu / A_cpu)


def test_rack_viscosity_ratio_uses_loop_fluid(cfg):
    c = _with(cfg, **{"hydraulics.manifolds.m": 1.0})
    hot, ref = props("pg25", 60.0), props("pg25", cfg["hydraulics"]["T_mu_ref_C"])
    fluids = {"sup": hot, "tcs": hot, "gpu": [ref, ref], "cpu": [ref, ref]}
    out = rack_components_dp(lpm_to_m3s(240.0), c, fluids)
    assert out["dp_manifolds_Pa"] == pytest.approx(15000.0 * hot["mu"] / ref["mu"], rel=1e-14)


def test_rack_density_ratio_uses_loop_fluid(cfg):
    hot, ref = props("pg25", 60.0), props("pg25", cfg["hydraulics"]["T_mu_ref_C"])
    fluids = {"sup": hot, "tcs": hot, "gpu": [ref, ref], "cpu": [ref, ref]}
    out = rack_components_dp(lpm_to_m3s(240.0), cfg, fluids)
    r = hot["rho"] / ref["rho"]
    assert out["dp_manifolds_Pa"] == pytest.approx(15000.0 * r, rel=1e-14)
    hx = cfg["hydraulics"]["cdu_hx_tcs"]
    assert out["dp_cdu_hx_Pa"] == pytest.approx(
        40000.0 * (240.0 / 180.0) ** hx["n"] * (hot["mu"] / ref["mu"]) ** hx["m"]
        * r ** (1 - hx["m"]), rel=1e-14)


def test_rack_components_conserve_mass(cfg):
    # V_tcs is measured at the supply density; each component sees V·ρ_sup/ρ_tcs (D20).
    sup, tcs = props("pg25", 25.0), props("pg25", 60.0)
    V = lpm_to_m3s(240.0)
    out = rack_components_dp(V, cfg, {"sup": sup, "tcs": tcs})
    same = rack_components_dp(V * sup["rho"] / tcs["rho"], cfg, {"sup": tcs, "tcs": tcs})
    for key, value in out.items():
        assert value == pytest.approx(same[key], rel=1e-15)


def test_split_short_fluid_list_raises(cfg, fluids_40C):
    short = fluids_40C | {"cpu": fluids_40C["cpu"][:1]}
    with pytest.raises(ValueError, match="branch_network"):
        branch_network(V_TRAY_M3S, cfg, short)


def test_split_endpoint_error_propagates(cfg, fluids_40C):
    c = _with(cfg, **{"plate.Re_turbulent_min": 1.0})  # every flowing plate is "turbulent"
    with pytest.raises(ValueError, match="turbulent"):
        branch_network(V_TRAY_M3S, c, fluids_40C)


def test_split_zero_flow(cfg, fluids_40C):
    out = branch_network(0.0, cfg, fluids_40C)
    assert out["V_gpu_branch_m3s"] == out["V_cpu_branch_m3s"] == out["dp_branch_Pa"] == 0.0


@pytest.mark.parametrize("changes", [{"gpus_in_series": 3}, {"cpus_per_tray": 0},
                                     {"gpus_per_tray": 0}])
def test_split_bad_topology_raises(cfg, fluids_40C, changes):
    with pytest.raises(ValueError, match="branch_network"):
        branch_network(V_TRAY_M3S, _with(cfg, **changes), fluids_40C)


def test_split_negative_flow_raises(cfg, fluids_40C):
    with pytest.raises(ValueError, match="branch_network"):
        branch_network(-V_TRAY_M3S, cfg, fluids_40C)


def test_split_no_convergence_raises(cfg, fluids_40C):
    with pytest.raises(RuntimeError, match="did not converge"):
        branch_network(V_TRAY_M3S, _with(cfg, **{"hydraulics.max_iter": 1}), fluids_40C)


def test_rack_components_at_reference_flows(cfg, fluids_40C):
    out = rack_components_dp(lpm_to_m3s(180.0), cfg, fluids_40C)
    assert out["dp_cdu_hx_Pa"] == pytest.approx(40000.0, rel=1e-14)
    assert out["dp_filter_Pa"] == pytest.approx(10000.0, rel=1e-14)
    tray = rack_components_dp(lpm_to_m3s(10.0 * cfg["n_trays"]), cfg, fluids_40C)
    assert tray["dp_tray_piping_Pa"] == pytest.approx(25000.0, rel=1e-14)


def test_system_dp_is_sum_of_parts(cfg, fluids_40C):
    out = system_dp(lpm_to_m3s(240.0), cfg, fluids_40C)
    parts = ("dp_manifolds_Pa", "dp_cdu_hx_Pa", "dp_filter_Pa", "dp_tray_piping_Pa",
             "dp_branch_Pa")
    assert out["dp_total_Pa"] == pytest.approx(sum(out[k] for k in parts), rel=1e-14)
    assert out["dp_manifolds_Pa"] == pytest.approx(15000.0, rel=1e-14)
    assert out["V_tray_m3s"] == pytest.approx(lpm_to_m3s(240.0) / cfg["n_trays"], rel=1e-14)
    assert system_dp(0.0, cfg, fluids_40C)["dp_total_Pa"] == 0.0
