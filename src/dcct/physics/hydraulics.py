"""TCS loop hydraulics, SPEC §5.4: component Δp, plate Δp (E10), tray flow split, system curve.

Python port of ``matlab/+dcct/{lpm_to_m3s,component_dp,plate_dp,branch_network,
rack_components_dp,system_dp}.m`` (same names, signatures and output fields; Brent via
``scipy.optimize.brentq`` here, ``fzero`` in MATLAB). Fluid properties are inputs, fixed by the
caller (decisions.md D9, D15).
"""

from scipy.optimize import brentq

from dcct.physics.coldplate import coldplate
from dcct.physics.props import props

LPM_PER_M3S = 60000.0  # 1 m³/s = 60 000 L/min
PLATE_DP_MODELS = ("physical", "quadratic")


def lpm_to_m3s(V_lpm: float) -> float:
    """Convert a volumetric flow from L/min (I/O boundary, SPEC §6) to m³/s."""
    return V_lpm / LPM_PER_M3S


def component_dp(V_m3s: float, comp: dict, mu_Pas: float, mu_ref_Pas: float,
                 rho_kgm3: float, rho_ref_kgm3: float) -> float:
    """Pressure drop of a lumped loop component, SPEC §5.4 power law with density factor (D19).

    Δp = Δp_ref·(V/V_ref)^n·(μ/μ_ref)^m·(ρ/ρ_ref)^(1−m)  (fixed geometry, Δp = ρv²F(Re), n + m = 2).

    Args:
        V_m3s: volumetric flow through the component [m³/s], >= 0.
        comp: ``dp_ref_Pa`` [Pa], ``V_ref_lpm`` [L/min], ``n`` [-], ``m`` [-].
        mu_Pas: dynamic viscosity at the operating temperature [Pa·s].
        mu_ref_Pas: dynamic viscosity at the reference temperature [Pa·s].
        rho_kgm3: density at the operating temperature [kg/m³].
        rho_ref_kgm3: density at the reference temperature [kg/m³].

    Returns:
        Δp [Pa].

    Raises:
        ValueError: negative flow.
    """
    if not V_m3s >= 0:
        raise ValueError(f"component_dp: V_m3s must be >= 0, got {V_m3s}")
    return (comp["dp_ref_Pa"] * (V_m3s / lpm_to_m3s(comp["V_ref_lpm"])) ** comp["n"]
            * (mu_Pas / mu_ref_Pas) ** comp["m"] * (rho_kgm3 / rho_ref_kgm3) ** (1 - comp["m"]))


def plate_dp(plate: dict, fluid: dict, V_m3s: float, hyd: dict) -> float:
    """Pressure drop of one cold plate, E10 (via ``coldplate``).

    ``hyd["plate_dp_model"]``: ``"physical"`` = E10 at V; ``"quadratic"`` = E10 at the reference
    flow scaled by (V/V_ref)² (pure-quadratic system for V8 only, decisions.md D16).

    Args:
        plate: ``cfg["plate"]``.
        fluid: ``props()`` output (``rho`` [kg/m³], ``cp``, ``k``, ``mu`` [Pa·s]).
        V_m3s: flow through the plate [m³/s], >= 0.
        hyd: ``cfg["hydraulics"]`` (``plate_dp_model``, ``plate_dp_V_ref_lpm`` [L/min]).

    Returns:
        Δp [Pa]; 0 at zero flow.

    Raises:
        ValueError: negative flow, unknown model, or from ``coldplate`` (e.g. turbulent Re, D8).
    """
    model = hyd["plate_dp_model"]
    if model not in PLATE_DP_MODELS:
        raise ValueError(f"plate_dp: plate_dp_model must be one of {PLATE_DP_MODELS}, "
                         f"got {model!r}")
    if not V_m3s >= 0:
        raise ValueError(f"plate_dp: V_m3s must be >= 0, got {V_m3s}")
    if V_m3s == 0:
        return 0.0
    if model == "physical":
        return coldplate(plate, fluid, V_m3s)["dp_plate_Pa"]
    V_ref_m3s = lpm_to_m3s(hyd["plate_dp_V_ref_lpm"])
    return coldplate(plate, fluid, V_ref_m3s)["dp_plate_Pa"] * (V_m3s / V_ref_m3s) ** 2


def branch_network(V_tray_m3s: float, cfg: dict, fluids: dict) -> dict:
    """Flow split inside one tray: all branches share one Δp (SPEC §4, §5.4; D15).

    GPU branches: ``gpus_per_tray / gpus_in_series`` identical branches of ``gpus_in_series``
    plates in series. CPU branch: one branch of ``cpus_per_tray`` plates in series. Because the
    GPU branches are identical, the split is one bracketed root on the per-GPU-branch flow x:
    Δp_gpu(x) − Δp_cpu(V_tray − n_gpu_br·x) = 0 on [0, V_tray/n_gpu_br]. Δp_gpu rises and Δp_cpu
    falls with x, so the endpoints have opposite signs and the root is unique.

    Args:
        V_tray_m3s: tray flow [m³/s], >= 0.
        cfg: full config (``gpus_per_tray``, ``gpus_in_series``, ``cpus_per_tray``, ``plate``,
            ``hydraulics``: ``tol_m3s`` [m³/s] absolute, ``max_iter`` [-]).
        fluids: ``sup``: ``props()`` dict at the tray inlet (= TCS supply); ``gpu``, ``cpu``:
            lists of ``props()`` dicts, one per series position. Branch flows are volume flows
            at the tray-inlet density ρ_sup, so n_br·x + y = V_tray conserves mass; plate k sees
            V·ρ_sup/ρ_k (D15 open item, owner's ρ_in form; D20).

    Returns:
        dict with ``V_gpu_branch_m3s``, ``V_cpu_branch_m3s`` [m³/s], ``n_gpu_branches`` [-],
        ``dp_branch_Pa`` [Pa] (GPU-branch side), ``residual_Pa`` [Pa], ``iterations`` [-].

    Raises:
        ValueError: negative flow, no GPU or CPU plate, ``gpus_per_tray`` not divisible by
            ``gpus_in_series``, or fewer fluids than series positions.
        RuntimeError: Brent did not converge within ``max_iter``.
    """
    n_ser, n_cpu, n_gpu = cfg["gpus_in_series"], cfg["cpus_per_tray"], cfg["gpus_per_tray"]
    if not (V_tray_m3s >= 0 and n_ser >= 1 and n_cpu >= 1 and n_gpu >= 1
            and n_gpu % n_ser == 0 and len(fluids["gpu"]) >= n_ser
            and len(fluids["cpu"]) >= n_cpu):
        raise ValueError(f"branch_network: need V_tray_m3s >= 0, gpus_per_tray >= 1 divisible "
                         f"by gpus_in_series, cpus_per_tray >= 1 and one fluid per series "
                         f"position; got {V_tray_m3s}, {n_gpu}, {n_ser}, {n_cpu}, "
                         f"{len(fluids['gpu'])} gpu / {len(fluids['cpu'])} cpu fluids")
    n_br = n_gpu // n_ser
    plate, hyd = cfg["plate"], cfg["hydraulics"]

    rho_sup = fluids["sup"]["rho"]

    def dp_series(V_m3s: float, fluid_list: list, n: int) -> float:
        # V is measured at ρ_sup, so plate k sees V_k = V·(ρ_sup/ρ_k) (D15, D20). Ratio first:
        # ρ/ρ is exactly 1, so equal properties give V_k == V bit for bit.
        return sum(plate_dp(plate, f, V_m3s * (rho_sup / f["rho"]), hyd) for f in fluid_list[:n])

    def g(x: float) -> float:
        y = max(V_tray_m3s - n_br * x, 0.0)  # max: rounding at the x = V_tray/n_br endpoint
        return dp_series(x, fluids["gpu"], n_ser) - dp_series(y, fluids["cpu"], n_cpu)

    if V_tray_m3s == 0:
        return _split(0.0, 0.0, n_br, 0.0, 0.0, 0)
    x, info = brentq(g, 0.0, V_tray_m3s / n_br, xtol=hyd["tol_m3s"], maxiter=hyd["max_iter"],
                     full_output=True, disp=False)
    if not info.converged:
        raise RuntimeError(f"branch_network: Brent did not converge in {hyd['max_iter']} "
                           f"iterations ({info.flag})")
    return _split(x, V_tray_m3s - n_br * x, n_br, dp_series(x, fluids["gpu"], n_ser),
                  abs(g(x)), info.iterations)


def _split(x: float, y: float, n_br: int, dp_Pa: float, residual_Pa: float,
           iterations: int) -> dict:
    return {"V_gpu_branch_m3s": x, "V_cpu_branch_m3s": y, "n_gpu_branches": n_br,
            "dp_branch_Pa": dp_Pa, "residual_Pa": residual_Pa, "iterations": iterations}


def rack_components_dp(V_tcs_m3s: float, cfg: dict, fluids: dict) -> dict:
    """Δp of the fixed loop components (everything except the plates), SPEC §5.4 table.

    Manifolds, CDU HX (TCS side) and filter carry V_tcs; tray piping/QDs carry V_tcs/n_trays.
    V_tcs is measured at the supply density; each component sees V_tcs·ρ_sup/ρ_tcs at its own
    properties (one mass flow, D20). Viscosity and density ratios use ``fluids["tcs"]`` against
    ``hydraulics.tcs_fluid`` at ``T_mu_ref_C``, where the Δp_ref values hold (D19).

    Args:
        V_tcs_m3s: TCS loop flow at the supply density [m³/s], >= 0.
        cfg: full config (``n_trays``, ``hydraulics``).
        fluids: ``sup``: ``props()`` dict at the TCS supply; ``tcs``: the lumped components'
            fluid (loop mean temperature in ``solve_rack``).

    Returns:
        dict with ``dp_manifolds_Pa``, ``dp_cdu_hx_Pa``, ``dp_filter_Pa``, ``dp_tray_piping_Pa``
        and their sum ``dp_components_Pa`` [Pa].

    Raises:
        ValueError: negative flow.
    """
    hyd = cfg["hydraulics"]
    tcs, ref = fluids["tcs"], props(hyd["tcs_fluid"], hyd["T_mu_ref_C"])
    f = (tcs["mu"], ref["mu"], tcs["rho"], ref["rho"])
    # One mass flow (D20). Ratio first: equal properties give V_m3s == V_tcs_m3s bit for bit.
    V_m3s = V_tcs_m3s * (fluids["sup"]["rho"] / tcs["rho"])
    V_tray_m3s = V_m3s / cfg["n_trays"]
    out = {
        "dp_manifolds_Pa": component_dp(V_m3s, hyd["manifolds"], *f),
        "dp_cdu_hx_Pa": component_dp(V_m3s, hyd["cdu_hx_tcs"], *f),
        "dp_filter_Pa": component_dp(V_m3s, hyd["filter"], *f),
        "dp_tray_piping_Pa": component_dp(V_tray_m3s, hyd["tray_piping"], *f),
    }
    out["dp_components_Pa"] = sum(out.values())
    return out


def system_dp(V_tcs_m3s: float, cfg: dict, fluids: dict) -> dict:
    """TCS system curve: fixed components plus one tray's branch Δp (trays identical, SPEC §4).

    Args:
        V_tcs_m3s: TCS loop flow [m³/s], >= 0.
        cfg: full config.
        fluids: ``sup`` (TCS supply = tray inlet; V_tcs is measured at its density), ``tcs``
            (lumped components) and ``gpu``/``cpu`` (per series position) ``props()`` dicts.

    Returns:
        ``rack_components_dp`` fields plus ``dp_branch_Pa``, ``dp_total_Pa`` [Pa],
        ``V_tray_m3s``, ``V_gpu_branch_m3s``, ``V_cpu_branch_m3s`` [m³/s], ``n_gpu_branches``,
        ``split_iterations`` [-].

    Raises:
        ValueError, RuntimeError: from ``component_dp`` / ``branch_network``.
    """
    out = rack_components_dp(V_tcs_m3s, cfg, fluids)
    V_tray_m3s = V_tcs_m3s / cfg["n_trays"]
    br = branch_network(V_tray_m3s, cfg, fluids)
    return out | {
        "dp_branch_Pa": br["dp_branch_Pa"],
        "dp_total_Pa": out["dp_components_Pa"] + br["dp_branch_Pa"],
        "V_tray_m3s": V_tray_m3s,
        "V_gpu_branch_m3s": br["V_gpu_branch_m3s"],
        "V_cpu_branch_m3s": br["V_cpu_branch_m3s"],
        "n_gpu_branches": br["n_gpu_branches"],
        "split_iterations": br["iterations"],
    }
