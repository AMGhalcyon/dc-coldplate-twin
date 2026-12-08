"""Base conduction + spreading resistance, SPEC §5.2 equation E7 (Lee, Song, Au & Moran 1995).

Python port of ``matlab/+dcct/spreading.m`` (same name, signature and output fields).
Lee's closed form overstates the exact series by ~31 % at the golden case (decisions.md D12).
"""

import math


def spreading(A_src_m2: float, A_p_m2: float, t_b_m: float, k_s_WmK: float,
              h_eff_Wm2K: float) -> dict:
    """1-D conduction plus maximum (centre) spreading resistance of the plate base (E7).

    Square areas are mapped to equal-area circles.

    Args:
        A_src_m2: heat-source (lid) footprint [m²], 0 < A_src_m2 <= A_p_m2.
        A_p_m2: plate (fin-array) area W·L [m²].
        t_b_m: base thickness [m].
        k_s_WmK: base conductivity [W/(m·K)].
        h_eff_Wm2K: uniform fin-side heat-transfer coefficient 1/(R_conv·A_p) [W/(m²·K)].

    Returns:
        dict with ``r1_m``, ``r2_m`` [m]; ``eps``, ``tau``, ``Bi``, ``lambda``, ``Phi``,
        ``psi_max`` [-]; ``R_base_KW`` [K/W] (1-D + spreading; do not add a separate 1-D term).

    Raises:
        ValueError: a non-positive input, or A_src_m2 > A_p_m2.
    """
    args = {"A_src_m2": A_src_m2, "A_p_m2": A_p_m2, "t_b_m": t_b_m, "k_s_WmK": k_s_WmK,
            "h_eff_Wm2K": h_eff_Wm2K}
    for name, value in args.items():
        if not value > 0:
            raise ValueError(f"spreading: {name} must be > 0, got {value}")
    if A_src_m2 > A_p_m2:
        raise ValueError(f"spreading: A_src_m2 = {A_src_m2} exceeds A_p_m2 = {A_p_m2}")

    r1_m = math.sqrt(A_src_m2 / math.pi)
    r2_m = math.sqrt(A_p_m2 / math.pi)
    eps = r1_m / r2_m
    tau = t_b_m / r2_m
    Bi = h_eff_Wm2K * r2_m / k_s_WmK
    lam = math.pi + 1 / (eps * math.sqrt(math.pi))
    th = math.tanh(lam * tau)
    Phi = (th + lam / Bi) / (1 + (lam / Bi) * th)
    psi_max = (eps * tau + (1 - eps) * Phi) / math.sqrt(math.pi)
    return {
        "r1_m": r1_m,
        "r2_m": r2_m,
        "eps": eps,
        "tau": tau,
        "Bi": Bi,
        "lambda": lam,
        "Phi": Phi,
        "psi_max": psi_max,
        "R_base_KW": psi_max / (math.sqrt(math.pi) * k_s_WmK * r1_m),
    }
