"""E7 Lee closed form vs the exact series (Python-only validation; decisions.md D12).

Lee is kept as SPEC'd (owner decision 2026-12-08). These tests pin down how far it is from
the exact series and that it errs on the conservative (high) side over a design sweep.
"""

import itertools

import pytest

from dcct.physics.spreading import spreading
from oracle.spreading_series import N_TERMS, R_base_exact_KW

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


@pytest.mark.parametrize(("eps", "t_b_mm"),
                         list(itertools.product([0.3, 0.45, 0.6, 0.75, 0.9], [1, 2, 3, 4])))
def test_lee_is_conservative_over_design_sweep(eps, t_b_mm):
    args = (eps**2 * A_P, A_P, t_b_mm * 1e-3, K_S, H_EFF)
    assert spreading(*args)["R_base_KW"] >= R_base_exact_KW(*args)
