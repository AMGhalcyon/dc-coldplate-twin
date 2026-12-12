"""E7 Lee closed form vs the exact series (Python-only validation; decisions.md D12).

Lee is kept as SPEC'd (owner decision 2026-12-08). These tests pin down how far it is from
the exact series and that it errs on the conservative (high) side over a design sweep.
"""

import itertools
import math

import pytest

from dcct.physics.config import load_config
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.plate_thermal import plate_thermal
from dcct.physics.props import props
from dcct.physics.spreading import spreading
from oracle.spreading_series import N_TERMS, R_base_exact_avg_KW, R_base_exact_KW

A_P = 0.060 * 0.060
K_S = 390.0
H_EFF = 1 / (0.0047471 * A_P)  # golden case, physics.md E7
GOLDEN_ARGS = (0.040 * 0.040, A_P, 2.0e-3, K_S, H_EFF)
LEE_OVER_EXACT_GOLDEN = 1.307  # 0.011795 / 0.009024


def test_series_converged_at_golden_case():
    r_n = R_base_exact_KW(*GOLDEN_ARGS, n_terms=N_TERMS)
    r_2n = R_base_exact_KW(*GOLDEN_ARGS, n_terms=2 * N_TERMS)
    assert r_n == pytest.approx(r_2n, rel=1e-6)


def test_lee_overestimates_exact_by_31_percent_at_golden_case():
    ratio = spreading(*GOLDEN_ARGS)["R_base_KW"] / R_base_exact_KW(*GOLDEN_ARGS)
    assert ratio == pytest.approx(LEE_OVER_EXACT_GOLDEN, rel=1e-2)


def test_average_over_centre_reaches_half_space_limit():
    # Isoflux disc on a half-space: centre 1/(πka), average 8/(3π²ka) (Yovanovich et al. 1998
    # Eq. 43, ψ = 4kaR = 32/(3π²) = 1.08076), so the ratio is 8/(3π).
    eps, tau, b_m = 1e-3, 10.0, 1.0
    A_p_m2, t_b_m = math.pi * b_m**2, tau * b_m
    args = (eps**2 * A_p_m2, A_p_m2, t_b_m, K_S, 1e9)  # Bi = h·b/k ≈ 2.6e6
    one_d_KW = t_b_m / (K_S * A_p_m2)
    n_terms = 200_000  # the source radius must be resolved: δ_N·ε ≈ 630
    ratio = ((R_base_exact_avg_KW(*args, n_terms=n_terms) - one_d_KW)
             / (R_base_exact_KW(*args, n_terms=n_terms) - one_d_KW))
    assert ratio == pytest.approx(8 / (3 * math.pi), rel=1e-3)


def test_golden_plate_centre_and_source_average():
    plate = load_config()["plate"]
    pt = plate_thermal(plate, props("pg25", 40.0), lpm_to_m3s(2.0))
    args = (plate["A_src_W_m"] * plate["A_src_L_m"], plate["W_m"] * plate["L_m"],
            plate["t_b_m"], plate["k_s_WmK"], pt["h_eff_Wm2K"])
    assert R_base_exact_KW(*args) == pytest.approx(0.009024, rel=1e-3)
    assert R_base_exact_avg_KW(*args) == pytest.approx(0.006963, rel=1e-3)  # owner's cross-check


@pytest.mark.parametrize(("eps", "t_b_mm"),
                         list(itertools.product([0.3, 0.45, 0.6, 0.75, 0.9], [1, 2, 3, 4])))
def test_lee_is_conservative_over_design_sweep(eps, t_b_mm):
    args = (eps**2 * A_P, A_P, t_b_mm * 1e-3, K_S, H_EFF)
    assert spreading(*args)["R_base_KW"] >= R_base_exact_KW(*args)
