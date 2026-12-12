"""Exact axisymmetric spreading series (tests only; never import from src/, not ported to MATLAB).

Isoflux disc of radius a on a coaxial disc of radius b and thickness t, uniform h on the far
face, adiabatic edge (Song, Lee & Au 1994; Yovanovich, Culham & Teertstra 1998). Separation of
variables gives the source-centre temperature rise per watt above the sink film, excluding
the film itself (same scope as E7's R_base):

    R = t/(k·π b²) + 2/(π k a) · Σ_n J1(δ_n ε) φ_n / (δ_n² J0²(δ_n)),   J1(δ_n) = 0,
    φ_n = (tanh(δ_n τ) + δ_n/Bi) / (1 + (δ_n/Bi) tanh(δ_n τ)),

with ε = a/b, τ = t/b, Bi = h b/k. Lee et al. replace the series by a single term with
δ → λ = π + 1/(ε√π). Terms decay like δ_n^(-3/2) with alternating sign.
"""

import math

import numpy as np
from scipy.special import j0, j1, jn_zeros

N_TERMS = 20000  # N vs 2N agree to < 1e-6 relative at the golden case


def R_base_exact_KW(A_src_m2: float, A_p_m2: float, t_b_m: float, k_s_WmK: float,
                    h_eff_Wm2K: float, n_terms: int = N_TERMS) -> float:
    """Centre (max) base resistance, 1-D + spreading, from the exact series [K/W]."""
    a = math.sqrt(A_src_m2 / math.pi)
    b = math.sqrt(A_p_m2 / math.pi)
    eps, tau, Bi = a / b, t_b_m / b, h_eff_Wm2K * b / k_s_WmK
    d = jn_zeros(1, n_terms)
    th = np.tanh(d * tau)
    phi = (th + d / Bi) / (1 + (d / Bi) * th)
    series = np.sum(j1(d * eps) * phi / (d**2 * j0(d) ** 2))
    return t_b_m / (k_s_WmK * A_p_m2) + 2 / (math.pi * k_s_WmK * a) * float(series)


def R_base_exact_avg_KW(A_src_m2: float, A_p_m2: float, t_b_m: float, k_s_WmK: float,
                        h_eff_Wm2K: float, n_terms: int = N_TERMS) -> float:
    """Source-area-average base resistance, 1-D + spreading, from the same exact series [K/W].

    The centre series is the surface profile Σ c_n J0(δ_n r/b) at r = 0; its mean over the source
    disc r <= a weights each term by 2·J1(δ_n ε)/(δ_n ε). Same as Yovanovich et al. (1998)
    Eqs. (12), (14), (17) with κ = 1.
    """
    a = math.sqrt(A_src_m2 / math.pi)
    b = math.sqrt(A_p_m2 / math.pi)
    eps, tau, Bi = a / b, t_b_m / b, h_eff_Wm2K * b / k_s_WmK
    d = jn_zeros(1, n_terms)
    th = np.tanh(d * tau)
    phi = (th + d / Bi) / (1 + (d / Bi) * th)
    weight = 2 * j1(d * eps) / (d * eps)
    series = np.sum(weight * j1(d * eps) * phi / (d**2 * j0(d) ** 2))
    return t_b_m / (k_s_WmK * A_p_m2) + 2 / (math.pi * k_s_WmK * a) * float(series)
