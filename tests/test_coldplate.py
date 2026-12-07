"""coldplate(): V1 limits and the plate part of the golden case (SPEC §5.2, §8, Appendix A)."""

import pytest

from dcct.physics.coldplate import coldplate, shah_london
from dcct.physics.config import load_config
from dcct.physics.props import props

REL_TOL = 1e-3  # V1 / V4: within 0.1 %
LPM_TO_M3S = 1 / 60000

# SPEC Appendix A (properties fixed at 40.0 degC, V = 2.0 L/min, Hausen).
GOLDEN = {
    "N_ch": 120,
    "D_h_m": 0.54545e-3,
    "alpha": 0.1,
    "v_ms": 0.30864,
    "Re": 125.66,
    "Pr": 11.052,
    "Gz": 12.626,
    "Nu_fd": 6.7879,
    "Nu": 7.4809,
    "h_Wm2K": 6663.3,
    "eta_fin": 0.68181,
    "A_eff_m2": 0.031614,
    "m_dot_kgs": 0.033664,
    "R_conv_KW": 0.0047471,
    "R_cal_KW": 0.0074851,
    "dp_channels_Pa": 3566.7,
}
GOLDEN_Q_W = 1400.0
GOLDEN_DT_COOLANT_K = 10.479


@pytest.fixture(scope="module")
def plate():
    return load_config()["plate"]


@pytest.fixture(scope="module")
def fluid_40C():
    return props("pg25", 40.0)


def _run(plate, fluid, V_lpm, **overrides):
    return coldplate({**plate, **overrides}, fluid, V_lpm * LPM_TO_M3S)


# --- V1: Shah-London limits (E3) -------------------------------------------------


def test_v1_parallel_plate_limit():
    fRe, Nu_fd = shah_london(0.0)
    assert fRe == pytest.approx(24.0, rel=REL_TOL)
    assert Nu_fd == pytest.approx(8.235, rel=REL_TOL)


def test_v1_square_duct_limit():
    fRe, Nu_fd = shah_london(1.0)
    assert fRe == pytest.approx(14.23, rel=REL_TOL)
    assert Nu_fd == pytest.approx(3.61, rel=REL_TOL)


# --- Golden case, plate part (E1-E6, E10) ------------------------------------------


@pytest.mark.parametrize("key", list(GOLDEN))
def test_golden_plate_part(plate, fluid_40C, key):
    out = _run(plate, fluid_40C, 2.0)
    assert out[key] == pytest.approx(GOLDEN[key], rel=REL_TOL)


def test_golden_coolant_temperature_rise(plate, fluid_40C):
    out = _run(plate, fluid_40C, 2.0)
    assert GOLDEN_Q_W * out["R_cal_KW"] == pytest.approx(GOLDEN_DT_COOLANT_K, rel=REL_TOL)


def test_golden_is_laminar(plate, fluid_40C):
    assert _run(plate, fluid_40C, 2.0)["regime_flag"] == "laminar"


def test_plate_dp_is_channels_plus_ports(plate, fluid_40C):
    out = _run(plate, fluid_40C, 2.0)
    assert out["dp_ports_Pa"] > 0
    assert out["dp_plate_Pa"] == pytest.approx(out["dp_channels_Pa"] + out["dp_ports_Pa"])


# --- Model switches and sanity checks ---------------------------------------------


def test_fully_developed_model_drops_hausen_term(plate, fluid_40C):
    out = _run(plate, fluid_40C, 2.0, nu_model="fully_developed")
    assert out["Nu"] == out["Nu_fd"]


def test_unknown_nu_model_raises(plate, fluid_40C):
    with pytest.raises(ValueError, match="nu_model"):
        _run(plate, fluid_40C, 2.0, nu_model="dittus_boelter")


def test_laminar_channel_dp_is_linear_in_flow(plate, fluid_40C):
    dp1 = _run(plate, fluid_40C, 1.0)["dp_channels_Pa"]
    dp2 = _run(plate, fluid_40C, 2.0)["dp_channels_Pa"]
    assert dp2 / dp1 == pytest.approx(2.0, rel=1e-12)


def test_transitional_reynolds_is_flagged(plate, fluid_40C):
    out = _run(plate, fluid_40C, 40.0)  # Re ~ 2513
    assert 2000 < out["Re"] < 3000
    assert out["regime_flag"] == "transitional"


def test_turbulent_reynolds_raises(plate, fluid_40C):
    with pytest.raises(ValueError, match="turbulent"):
        _run(plate, fluid_40C, 50.0)  # Re ~ 3142


def test_nonpositive_flow_raises(plate, fluid_40C):
    with pytest.raises(ValueError, match="V_plate_m3s"):
        coldplate(plate, fluid_40C, 0.0)
