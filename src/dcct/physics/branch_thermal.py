"""Thermal chain along one branch of series cold plates (E9 series rule, §5.3 for GPUs).

Python port of ``matlab/+dcct/branch_thermal.m`` (same name, signature and output fields).
"""

import math

from dcct.physics.coldplate import coldplate
from dcct.physics.leakage import leakage
from dcct.physics.plate_thermal import plate_thermal
from dcct.physics.props import enthalpy, enthalpy_inv

KINDS = ("gpu", "cpu")


def branch_thermal(T_in_C: float, V_branch_m3s: float, n_series: int, kind: str, u: float,
                   cfg: dict, fluids_branch: list) -> dict:
    """Plate-by-plate temperatures along a branch: h(T_in,k+1) = h(T_in,k) + Q_k/ṁ (E9, D20).

    GPU plates: ``plate_thermal`` (E1–E9) then ``leakage`` (§5.3) at the plate's own inlet, so
    a downstream GPU sees pre-heated coolant. CPU plates: Q = u·P_cpu, caloric rise only (no CPU
    junction model; decisions.md D15). The outlet comes from the exact enthalpy inverse of the
    loop fluid (``hydraulics.tcs_fluid``), so ΣQ_k = ṁ·(h_out − h_in) to round-off; R_cal in
    the junction temperature uses the fluid's ``cp_cal`` (the secant over the plate, D20).

    Args:
        T_in_C: branch inlet temperature [°C], finite.
        V_branch_m3s: branch volume flow at the first plate's density [m³/s], > 0. The mass
            flow ṁ = ρ_1·V is the same at every plate, so plate k sees V·ρ_1/ρ_k (D15).
        n_series: plates in series [-], >= 1.
        kind: ``"gpu"`` or ``"cpu"``.
        u: utilisation [-], finite, >= 0.
        cfg: full config (``plate``, ``gpu_tdp_W``, ``cpu_power_W``, ``leakage``,
            ``hydraulics.tcs_fluid``).
        fluids_branch: ``props()`` dicts, one per series position (at least ``n_series``).

    Returns:
        dict with per-plate lists ``T_in_C``, ``T_out_C`` [°C], ``Q_W`` [W], ``T_j_C`` [°C] and
        ``kappa`` [-] (NaN for CPU plates); ``T_out_branch_C`` [°C], ``Q_branch_W`` [W].

    Raises:
        ValueError: bad input, or from ``coldplate`` / ``leakage``.
        PropertyRangeError: an outlet above the property table (a ``ValueError``; D20).
        ThermalRunawayError: from ``leakage`` (no steady state for a GPU plate).
    """
    if not (kind in KINDS and n_series >= 1 and len(fluids_branch) >= n_series
            and math.isfinite(T_in_C) and math.isfinite(u) and u >= 0):
        raise ValueError(f"branch_thermal: need kind in {KINDS}, n_series >= 1, one fluid per "
                         f"plate, finite T_in_C and finite u >= 0; got {kind!r}, {n_series}, "
                         f"{len(fluids_branch)}, {T_in_C}, {u}")
    out = {"T_in_C": [], "T_out_C": [], "Q_W": [], "T_j_C": [], "kappa": []}
    T_C = T_in_C
    rho_1 = fluids_branch[0]["rho"]
    m_dot_kgs = rho_1 * V_branch_m3s
    name = cfg["hydraulics"]["tcs_fluid"]
    for fluid in fluids_branch[:n_series]:
        # One mass flow through the series (D15). Ratio first: equal ρ gives V_m3s == V exactly.
        V_m3s = V_branch_m3s * (rho_1 / fluid["rho"])
        if kind == "gpu":
            pt = plate_thermal(cfg["plate"], fluid, V_m3s)
            lk = leakage(T_C, pt["R_total_KW"], u, cfg["gpu_tdp_W"], cfg["leakage"])
            Q_W, T_j_C, kappa = lk["P_gpu_W"], lk["T_j_C"], lk["kappa"]
        else:
            Q_W = u * cfg["cpu_power_W"]
            coldplate(cfg["plate"], fluid, V_m3s)  # regime guard (D8) on the CPU plate too
            T_j_C = kappa = math.nan
        T_out_C = enthalpy_inv(name, enthalpy(name, T_C) + Q_W / m_dot_kgs)
        for key, value in zip(out, (T_C, T_out_C, Q_W, T_j_C, kappa), strict=True):
            out[key].append(value)
        T_C = T_out_C
    return out | {"T_out_branch_C": T_C, "Q_branch_W": sum(out["Q_W"])}
