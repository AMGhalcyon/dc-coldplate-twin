"""CDU plate HX, counterflow ε-NTU (SPEC §5.5): V3 limits, Appendix A sizing, flow scaling,
film-property correction (D21)."""

import copy
import math

import pytest

from dcct.physics.cdu_hx import cdu_hx, eps_counterflow, film_factor, size_cdu
from dcct.physics.config import load_config
from dcct.physics.props import enthalpy, props, props_mean

TOL = 1e-9


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def sized(cfg):
    return size_cdu(cfg)


def at_ref(sized, cp_tcs, cp_fws):
    """Stream props equal to the D21 references (film factors 1) with a chosen caloric c_p."""
    return sized["props_ref_tcs"] | {"cp_cal": cp_tcs}, sized["props_ref_fws"] | {"cp_cal": cp_fws}


@pytest.mark.parametrize("NTU", [0.1, 1.0, 5.417, 20.0])
def test_v3_cr_to_zero_is_one_minus_exp(NTU):
    assert eps_counterflow(NTU, 1e-12, TOL) == pytest.approx(1 - math.exp(-NTU), rel=1e-5)


@pytest.mark.parametrize("NTU", [0.1, 1.0, 5.417, 20.0])
def test_v3_cr_one_branch_is_continuous(NTU):
    balanced = eps_counterflow(NTU, 1.0, TOL)
    assert balanced == NTU / (1 + NTU)
    assert eps_counterflow(NTU, 0.999999, TOL) == pytest.approx(balanced, rel=1e-5)


@pytest.mark.parametrize(("NTU", "C_r"), [(-0.1, 0.5), (1.0, -0.1), (1.0, 1.1), (math.nan, 0.5)])
def test_eps_bad_input_raises(NTU, C_r):
    with pytest.raises(ValueError, match="eps_counterflow"):
        eps_counterflow(NTU, C_r, TOL)


def test_size_cdu_reproduces_appendix_a(sized):
    assert sized["Q_W"] == 120000
    assert sized["C_tcs_WK"] == pytest.approx(12020, rel=1e-3)
    assert sized["T_tcs_ret_C"] - sized["T_tcs_sup_C"] == pytest.approx(9.98, rel=1e-3)
    assert sized["C_fws_WK"] == pytest.approx(10400, rel=1e-3)
    assert sized["C_r"] == pytest.approx(0.865, rel=1e-3)
    assert sized["eps"] == pytest.approx(0.8886, rel=1e-3)
    assert sized["NTU"] == pytest.approx(5.417, rel=1e-3)
    assert sized["UA_ref_WK"] == pytest.approx(56400, rel=1e-3)
    assert sized["T_fws_ret_C"] == pytest.approx(43.53, rel=1e-3)


def test_design_point_returns_design_duty(cfg, sized):
    # At the reference flows UA = UA_ref, so the HX reproduces the sizing point exactly.
    pt = props("pg25", cfg["cdu"]["T_props_tcs_C"])
    pw = props("water", cfg["cdu"]["T_props_fws_C"])
    out = cdu_hx(sized["T_tcs_ret_C"], sized["T_fws_sup_C"], sized["m_tcs_ref_kgs"],
                 sized["m_fws_ref_kgs"], *at_ref(sized, pt["cp"], pw["cp"]), sized, cfg)
    assert out["UA_WK"] == pytest.approx(sized["UA_ref_WK"], rel=1e-14)
    assert out["Q_W"] == pytest.approx(120000, rel=1e-12)


def test_film_references_are_the_design_stream_means(sized):
    assert sized["T_ref_tcs_C"] == pytest.approx(39.99, abs=0.005)
    assert sized["T_ref_fws_C"] == pytest.approx(37.77, abs=0.005)


def test_film_factor_is_exactly_one_at_the_reference_means(cfg, sized):
    # D21: the stream means of the design point give f = 1 exactly, so UA = UA_ref.
    p_t = props_mean("pg25", sized["T_tcs_ret_C"], sized["T_tcs_sup_C"])
    p_f = props_mean("water", sized["T_fws_sup_C"], sized["T_fws_ret_C"])
    out = cdu_hx(sized["T_tcs_ret_C"], sized["T_fws_sup_C"], sized["m_tcs_ref_kgs"],
                 sized["m_fws_ref_kgs"], p_t, p_f, sized, cfg)
    assert out["film_tcs"] == 1.0 and out["film_fws"] == 1.0
    assert out["UA_WK"] == sized["UA_ref_WK"]


def test_design_point_keeps_its_approach(cfg, sized):
    # Design flows and inlets with stream-mean props: approach 3.0 K within the sizing tolerance.
    p_t = props_mean("pg25", sized["T_tcs_ret_C"], sized["T_tcs_sup_C"])
    p_f = props_mean("water", sized["T_fws_sup_C"], sized["T_fws_ret_C"])
    out = cdu_hx(sized["T_tcs_ret_C"], sized["T_fws_sup_C"], sized["m_tcs_ref_kgs"],
                 sized["m_fws_ref_kgs"], p_t, p_f, sized, cfg)
    assert out["T_tcs_out_C"] - sized["T_fws_sup_C"] == pytest.approx(3.0, rel=1e-3)


def test_film_factor_full_scaling(cfg, sized):
    # (1/h)/(1/h_ref) = (μ/μr)^(0.7 − 1/3)·(c_p/c_p,r)^(−1/3)·(k/k_r)^(−2/3) (D21).
    p, r = props("water", 20.0), sized["props_ref_fws"]
    expected = ((p["mu"] / r["mu"]) ** (0.7 - 1 / 3) * (p["cp"] / r["cp"]) ** (-1 / 3)
                * (p["k"] / r["k"]) ** (-2 / 3))
    n, n_Pr = cfg["cdu"]["UA_flow_exponent"], cfg["cdu"]["Pr_exponent"]
    assert film_factor(p, r, n, n_Pr) == pytest.approx(expected, rel=1e-14)
    assert expected > 1  # colder, more viscous water: larger film resistance


def test_cold_streams_lower_ua_and_warm_raise_it(cfg, sized):
    def ua(T_t, T_f):
        return cdu_hx(T_t + 5, T_f - 5, sized["m_tcs_ref_kgs"], sized["m_fws_ref_kgs"],
                      props_mean("pg25", T_t + 5, T_t - 5), props_mean("water", T_f - 5, T_f + 5),
                      sized, cfg)["UA_WK"]
    assert ua(25.0, 20.0) < sized["UA_ref_WK"] < ua(55.0, 50.0)


def test_outlets_close_enthalpy_balance(cfg, sized):
    m_t, m_f = 0.9 * sized["m_tcs_ref_kgs"], 1.1 * sized["m_fws_ref_kgs"]
    out = cdu_hx(50.0, 30.0, m_t, m_f, *at_ref(sized, 3990.0, 4180.0), sized, cfg)
    assert m_t * (enthalpy("pg25", 50.0) - enthalpy("pg25", out["T_tcs_out_C"])) == \
        pytest.approx(out["Q_W"], rel=1e-12)
    assert m_f * (enthalpy("water", out["T_fws_out_C"]) - enthalpy("water", 30.0)) == \
        pytest.approx(out["Q_W"], rel=1e-12)


def test_ua_flow_scaling_and_fouling(cfg, sized):
    # 1/UA = (1/(2 UA_ref))·[(m_h,ref/m_h)^n + (m_c,ref/m_c)^n]/φ (SPEC §5.5).
    n = cfg["cdu"]["UA_flow_exponent"]
    c = copy.deepcopy(cfg)
    c["cdu"]["phi_UA"] = 0.8
    m_t, m_f = 0.5 * sized["m_tcs_ref_kgs"], 1.2 * sized["m_fws_ref_kgs"]
    out = cdu_hx(45.0, 30.0, m_t, m_f, *at_ref(sized, 3990.0, 4180.0), sized, c)
    expected = 0.8 * 2 * sized["UA_ref_WK"] / (2.0**n + (1 / 1.2) ** n)
    assert out["UA_WK"] == pytest.approx(expected, rel=1e-14)


def test_no_driving_temperature_no_duty(cfg, sized):
    out = cdu_hx(30.0, 30.0, sized["m_tcs_ref_kgs"], sized["m_fws_ref_kgs"],
                 *at_ref(sized, 3990.0, 4180.0), sized, cfg)
    assert out["Q_W"] == 0.0


@pytest.mark.parametrize(("m_t", "phi"), [(0.0, 1.0), (1.0, 0.0), (1.0, 1.1)])
def test_cdu_bad_input_raises(cfg, sized, m_t, phi):
    c = copy.deepcopy(cfg)
    c["cdu"]["phi_UA"] = phi
    with pytest.raises(ValueError, match="cdu_hx"):
        cdu_hx(45.0, 30.0, m_t, 1.0, *at_ref(sized, 3990.0, 4180.0), sized, c)


def test_size_cdu_rejects_impossible_design(cfg):
    c = copy.deepcopy(cfg)
    c["cdu_approach_K"] = 0.0  # zero approach with C_fws < C_tcs needs eps = C_tcs/C_fws > 1
    with pytest.raises(ValueError, match="outside"):
        size_cdu(c)


def test_size_cdu_equal_capacity_branch(cfg):
    c = copy.deepcopy(cfg)
    c["cdu"]["Cr_equal_tol"] = 1.0  # force the C_r = 1 closed form
    s = size_cdu(c)
    assert s["NTU"] == pytest.approx(s["eps"] / (1 - s["eps"]), rel=1e-15)
