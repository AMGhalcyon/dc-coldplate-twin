"""GPU leakage-power coupling, SPEC §5.3, solved on E9 (decisions.md D14).

Python port of ``matlab/+dcct/leakage.m`` (same name, signature and output fields; Brent via
``scipy.optimize.brentq`` here, ``fzero`` in MATLAB, both to an absolute ``tol_K``).
"""

import math

from scipy.optimize import brentq


class ThermalRunawayError(RuntimeError):
    """No steady state (T_in >= T_in_runaway). ``solve_rack_batch`` must flag it, not crash.

    A ``RuntimeError``, not a ``ValueError``, so that catching bad input never swallows runaway.
    """


def leakage(T_in_C: float, R_total_KW: float, u: float, gpu_tdp_W: float, leak: dict) -> dict:
    """Junction temperature and GPU power with temperature-dependent leakage (§5.3, E9).

    Root of h(T) = T − T_in − R_total·(P_dyn + P_leak(T)), with
    P_leak = f_leak·TDP·exp(β(T − T_ref)) and P_dyn = u(1 − f_leak)·TDP.
    h is concave with its maximum at T* = T_ref + ln(1/(β·R_total·f_leak·TDP))/β, where
    κ = β·P_leak·R_total = 1. A steady state exists iff h(T*) > 0, i.e.
    T_in < T_in_runaway = T* − R_total·P_dyn − 1/β (closed form, checked first). The stable
    root is then bracketed by [T_in, T*] (h(T_in) < 0 < h(T*)) and found by Brent.
    Without feedback (β·f_leak = 0): T_j = T_in + R_total·(P_dyn + f_leak·TDP).

    Args:
        T_in_C: plate coolant inlet temperature [°C].
        R_total_KW: junction-to-inlet resistance from ``plate_thermal`` [K/W], > 0.
        u: GPU utilisation [-], >= 0.
        gpu_tdp_W: GPU thermal design power [W], > 0.
        leak: ``cfg["leakage"]``: ``f_leak`` [-] in [0, 1), ``beta_perK`` [1/K] >= 0,
            ``T_ref_C`` [°C], ``tol_K`` (absolute root tolerance) [K], ``max_iter`` [-].

    Returns:
        dict with ``T_j_C`` [°C]; ``P_gpu_W``, ``P_dyn_W``, ``P_leak_W`` [W]; ``kappa`` [-]
        (at the root, < 1); ``feedback_gain`` = 1/(1 − κ) = dT_j/dT_in [-];
        ``iterations`` [-] (Brent; 0 without feedback); ``residual_K`` = |h(T_j)| [K];
        ``T_in_runaway_C`` [°C] (inf without feedback).

    Raises:
        ValueError: bad input (including non-finite T_in_C).
        ThermalRunawayError: T_in_C >= T_in_runaway_C (no steady state; decisions.md D14), or
            κ >= 1 at the root because T_in_C lies within rounding of the threshold.
        RuntimeError: Brent did not converge within ``max_iter`` (cannot happen with a valid
            bracket unless ``max_iter`` is set far too low).
    """
    f, beta, T_ref_C = leak["f_leak"], leak["beta_perK"], leak["T_ref_C"]
    if not (math.isfinite(T_in_C) and R_total_KW > 0 and gpu_tdp_W > 0 and u >= 0
            and 0 <= f < 1 and beta >= 0):
        raise ValueError(f"leakage: need finite T_in_C, R_total_KW > 0, gpu_tdp_W > 0, u >= 0, "
                         f"0 <= f_leak < 1, beta_perK >= 0; got {T_in_C}, {R_total_KW}, "
                         f"{gpu_tdp_W}, {u}, {f}, {beta}")
    P_dyn_W = u * (1 - f) * gpu_tdp_W
    P_leak_ref_W = f * gpu_tdp_W
    kappa_ref = beta * R_total_KW * P_leak_ref_W  # kappa at T_j = T_ref

    if kappa_ref == 0:  # f_leak = 0 or beta = 0: leakage (if any) is temperature-independent
        T_j_C = T_in_C + R_total_KW * (P_dyn_W + P_leak_ref_W)
        return _result(T_j_C, P_dyn_W, P_leak_ref_W, 0.0, 0, 0.0, math.inf)

    T_star_C = T_ref_C - math.log(kappa_ref) / beta  # not log(1/k): 1/k overflows for denormal k
    T_in_runaway_C = T_star_C - R_total_KW * P_dyn_W - 1 / beta
    if T_in_C >= T_in_runaway_C:
        raise ThermalRunawayError(
            f"leakage: no steady state: thermal runaway (a real GPU would throttle); "
            f"T_in = {T_in_C:.3f} C >= T_in_runaway = {T_in_runaway_C:.3f} C")

    def h(T_C: float) -> float:
        return T_C - T_in_C - R_total_KW * (P_dyn_W + P_leak_ref_W
                                            * math.exp(beta * (T_C - T_ref_C)))

    T_j_C, info = brentq(h, T_in_C, T_star_C, xtol=leak["tol_K"], maxiter=leak["max_iter"],
                         full_output=True, disp=False)
    if not info.converged:
        raise RuntimeError(f"leakage: Brent did not converge in {leak['max_iter']} iterations "
                           f"on [{T_in_C:.3f}, {T_star_C:.3f}] C ({info.flag})")
    P_leak_W = P_leak_ref_W * math.exp(beta * (T_j_C - T_ref_C))
    kappa = beta * P_leak_W * R_total_KW
    if kappa >= 1:  # T_in within rounding of T_in_runaway: the double-root boundary (D14)
        raise ThermalRunawayError(
            f"leakage: no steady state: thermal runaway (a real GPU would throttle); "
            f"kappa = {kappa!r} >= 1 at T_in = {T_in_C!r} C, within rounding of "
            f"T_in_runaway = {T_in_runaway_C!r} C")
    return _result(T_j_C, P_dyn_W, P_leak_W, kappa, info.iterations, abs(h(T_j_C)),
                   T_in_runaway_C)


def _result(T_j_C: float, P_dyn_W: float, P_leak_W: float, kappa: float, iterations: int,
            residual_K: float, T_in_runaway_C: float) -> dict:
    return {
        "T_j_C": T_j_C,
        "P_gpu_W": P_dyn_W + P_leak_W,
        "P_dyn_W": P_dyn_W,
        "P_leak_W": P_leak_W,
        "kappa": kappa,
        "feedback_gain": 1 / (1 - kappa),
        "iterations": iterations,
        "residual_K": residual_K,
        "T_in_runaway_C": T_in_runaway_C,
    }
