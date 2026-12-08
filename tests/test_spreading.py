"""spreading(): V2 limits and the golden-case E7 intermediates (SPEC §5.2 E7, §8, physics.md)."""

import math

import pytest

from dcct.physics.spreading import spreading

REL_TOL = 1e-3  # V2 / V4
K_S = 390.0

# Golden case (physics.md E7): A_src 40x40 mm, A_p 60x60 mm, t_b 2 mm, h_eff from R_conv.
GOLDEN_ARGS = (0.040 * 0.040, 0.060 * 0.060, 2.0e-3, K_S, 1 / (0.0047471 * 0.0036))
GOLDEN = {
    "r1_m": 22.568e-3,
    "r2_m": 33.851e-3,
    "eps": 0.66667,
    "tau": 0.059082,
    "Bi": 5.0790,
    "lambda": 3.9879,
    "Phi": 0.86025,
    "psi_max": 0.18400,
    "R_base_KW": 0.011795,
}


def test_v2_full_coverage_is_one_dimensional():
    A_p, t_b = 0.0036, 2.0e-3
    out = spreading(A_p, A_p, t_b, K_S, 5.0e4)
    assert out["R_base_KW"] == pytest.approx(t_b / (K_S * A_p), rel=REL_TOL)


def test_v2_half_space_limit():
    # eps -> 0, tau -> inf, Bi -> inf with eps*tau -> 0: isoflux disc on a half-space.
    A_p = 1.0
    r2 = math.sqrt(A_p / math.pi)
    out = spreading(1e-10 * A_p, A_p, t_b_m=r2, k_s_WmK=K_S, h_eff_Wm2K=1e9 * K_S / r2)
    assert out["eps"] == pytest.approx(1e-5)
    assert out["R_base_KW"] == pytest.approx(1 / (math.pi * K_S * out["r1_m"]), rel=REL_TOL)


@pytest.mark.parametrize("key", list(GOLDEN))
def test_golden_intermediates(key):
    assert spreading(*GOLDEN_ARGS)[key] == pytest.approx(GOLDEN[key], rel=REL_TOL)


def test_golden_one_dimensional_part():
    out = spreading(*GOLDEN_ARGS)
    R_1d = out["eps"] * out["tau"] / (math.pi * K_S * out["r1_m"])
    assert R_1d == pytest.approx(0.0014245, rel=REL_TOL)


@pytest.mark.parametrize("index", range(5))
def test_nonpositive_input_raises(index):
    args = list(GOLDEN_ARGS)
    args[index] = 0.0
    with pytest.raises(ValueError, match="must be > 0"):
        spreading(*args)


def test_source_larger_than_plate_raises():
    with pytest.raises(ValueError, match="exceeds"):
        spreading(0.004, 0.0036, 2.0e-3, K_S, 5.0e4)
