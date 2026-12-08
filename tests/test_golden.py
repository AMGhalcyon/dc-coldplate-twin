"""V4: full golden case through plate_thermal (E1–E10) vs Appendix A and the Appendix B oracle.

Tolerance is the V4 criterion (0.1 %), not tighter: CoolProp is unpinned, and the oracle calls
CoolProp directly while the implementation reads the shared property CSV.
"""

import pytest

from dcct.physics.config import load_config
from dcct.physics.plate_thermal import plate_thermal
from dcct.physics.props import props
from oracle.golden_case_oracle import golden

REL_TOL = 1e-3
Q_W, T_IN_C, V_M3S = 1400.0, 35.0, 2.0 / 60000

APPENDIX_A = {
    "R_base_KW": 0.011795,
    "R_TIM_KW": 0.001875,
    "R_plate_KW": 0.024027,
    "R_total_KW": 0.035902,
}
APPENDIX_A_T_J_C = 85.263

# oracle key -> plate_thermal key
ORACLE_KEYS = {
    "Re": "Re",
    "h": "h_Wm2K",
    "R_conv": "R_conv_KW",
    "R_cal": "R_cal_KW",
    "R_base": "R_base_KW",
    "R_TIM": "R_TIM_KW",
    "R_total": "R_total_KW",
    "dp_channels_Pa": "dp_channels_Pa",
}


@pytest.fixture(scope="module")
def out():
    return plate_thermal(load_config()["plate"], props("pg25", 40.0), V_M3S)


@pytest.fixture(scope="module")
def oracle():
    return golden()


@pytest.mark.parametrize("key", list(APPENDIX_A))
def test_resistances_match_appendix_a(out, key):
    assert out[key] == pytest.approx(APPENDIX_A[key], rel=REL_TOL)


def test_junction_temperature_matches_appendix_a(out):
    assert T_IN_C + Q_W * out["R_total_KW"] == pytest.approx(APPENDIX_A_T_J_C, rel=REL_TOL)


@pytest.mark.parametrize("key", list(ORACLE_KEYS))
def test_matches_oracle(out, oracle, key):
    assert out[ORACLE_KEYS[key]] == pytest.approx(oracle[key], rel=REL_TOL)


def test_junction_temperature_matches_oracle(out, oracle):
    assert T_IN_C + Q_W * out["R_total_KW"] == pytest.approx(oracle["T_j"], rel=REL_TOL)


def test_series_sum_is_consistent(out):
    assert out["R_total_KW"] == pytest.approx(
        out["R_jc_KW"] + out["R_TIM_KW"] + out["R_base_KW"] + out["R_conv_KW"] + out["R_cal_KW"],
        rel=1e-12)
