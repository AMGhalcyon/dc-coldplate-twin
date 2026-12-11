"""CDU liquid-to-liquid plate HX, counterflow ε-NTU (SPEC §5.5).

Python port of ``matlab/+dcct/{eps_counterflow,size_cdu,cdu_hx}.m`` (same names, signatures and
output fields). TCS side = hot stream (PG25), FWS side = cold stream (water).
"""

import math

from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.props import enthalpy, enthalpy_inv, props
from dcct.physics.pump import design_heat_W


def eps_counterflow(NTU: float, C_r: float, Cr_equal_tol: float) -> float:
    """Counterflow effectiveness (SPEC §5.5).

    ε = (1 − e^(−NTU(1−C_r)))/(1 − C_r·e^(−NTU(1−C_r))); ε = NTU/(1 + NTU) if |1 − C_r| < tol.

    Args:
        NTU: number of transfer units [-], >= 0.
        C_r: capacity ratio C_min/C_max [-], in [0, 1].
        Cr_equal_tol: |1 − C_r| below which the balanced branch is used [-].

    Returns:
        ε [-].

    Raises:
        ValueError: NTU < 0 or C_r outside [0, 1] (or NaN).
    """
    if not (NTU >= 0 and 0 <= C_r <= 1):
        raise ValueError(f"eps_counterflow: need NTU >= 0 and 0 <= C_r <= 1, got {NTU}, {C_r}")
    if abs(1 - C_r) < Cr_equal_tol:
        return NTU / (1 + NTU)
    x = math.exp(-NTU * (1 - C_r))
    return (1 - x) / (1 - C_r * x)


def size_cdu(cfg: dict) -> dict:
    """UA_ref from the CDU design point (SPEC §5.5, Appendix A; decisions.md D20).

    Design: Q_design (120 kW), TCS ``design.v_tcs_lpm`` (180 L/min) of PG25 at
    ``cdu.T_props_tcs_C``, FWS ``v_fws_design_lpm`` (150 L/min) of water at
    ``cdu.T_props_fws_C``, T_fws_sup = ``design.T_fws_sup_C``, approach T_tcs_sup − T_fws_sup =
    ``cdu_approach_K``. Point properties, as Appendix A (a design calculation, not the loop).
    ε = Q/(C_min·(T_tcs_ret − T_fws_sup)), NTU from the exact counterflow inverse
    NTU = ln((1 − ε·C_r)/(1 − ε))/(1 − C_r) (ε/(1 − ε) if balanced), UA_ref = NTU·C_min.
    The film-property references (D21) are the properties at the two stream means of this
    design point, (T_tcs_sup + T_tcs_ret)/2 and (T_fws_sup + T_fws_ret)/2; they do not enter
    the sizing.

    Args:
        cfg: full config (``design``, ``cdu``, ``cdu_approach_K``, ``v_fws_design_lpm``,
            ``hydraulics.tcs_fluid``, ``fws_fluid``, rack powers).

    Returns:
        dict with ``UA_ref_WK`` [W/K], ``m_tcs_ref_kgs``, ``m_fws_ref_kgs`` [kg/s], ``C_tcs_WK``,
        ``C_fws_WK`` [W/K], ``C_r``, ``eps``, ``NTU`` [-], ``Q_W`` [W], ``T_fws_sup_C``,
        ``T_tcs_sup_C``, ``T_tcs_ret_C``, ``T_fws_ret_C``, ``T_ref_tcs_C``, ``T_ref_fws_C``
        [°C], ``props_ref_tcs``, ``props_ref_fws`` (``props`` dicts at the stream means; D21).

    Raises:
        ValueError: the design point needs ε outside (0, 1) (approach too small for the flows).
    """
    cdu, design = cfg["cdu"], cfg["design"]
    Q_W = design_heat_W(cfg)
    pt = props(cfg["hydraulics"]["tcs_fluid"], cdu["T_props_tcs_C"])
    pw = props(cfg["fws_fluid"], cdu["T_props_fws_C"])
    m_t = pt["rho"] * lpm_to_m3s(design["v_tcs_lpm"])
    m_f = pw["rho"] * lpm_to_m3s(cfg["v_fws_design_lpm"])
    C_t, C_f = m_t * pt["cp"], m_f * pw["cp"]
    T_fws_sup_C = design["T_fws_sup_C"]
    T_tcs_sup_C = T_fws_sup_C + cfg["cdu_approach_K"]
    T_tcs_ret_C = T_tcs_sup_C + Q_W / C_t
    C_min, C_r = min(C_t, C_f), min(C_t, C_f) / max(C_t, C_f)
    eps = Q_W / (C_min * (T_tcs_ret_C - T_fws_sup_C))
    if not 0 < eps < 1:
        raise ValueError(f"size_cdu: design point needs eps = {eps} outside (0, 1)")
    if abs(1 - C_r) < cdu["Cr_equal_tol"]:
        NTU = eps / (1 - eps)
    else:
        NTU = math.log((1 - eps * C_r) / (1 - eps)) / (1 - C_r)
    T_fws_ret_C = T_fws_sup_C + Q_W / C_f
    T_ref_tcs_C = (T_tcs_sup_C + T_tcs_ret_C) / 2
    T_ref_fws_C = (T_fws_sup_C + T_fws_ret_C) / 2
    return {"UA_ref_WK": NTU * C_min, "m_tcs_ref_kgs": m_t, "m_fws_ref_kgs": m_f,
            "C_tcs_WK": C_t, "C_fws_WK": C_f, "C_r": C_r, "eps": eps, "NTU": NTU, "Q_W": Q_W,
            "T_fws_sup_C": T_fws_sup_C, "T_tcs_sup_C": T_tcs_sup_C, "T_tcs_ret_C": T_tcs_ret_C,
            "T_fws_ret_C": T_fws_ret_C, "T_ref_tcs_C": T_ref_tcs_C, "T_ref_fws_C": T_ref_fws_C,
            "props_ref_tcs": props(cfg["hydraulics"]["tcs_fluid"], T_ref_tcs_C),
            "props_ref_fws": props(cfg["fws_fluid"], T_ref_fws_C)}


def film_factor(p: dict, p_ref: dict, n: float, n_Pr: float) -> float:
    """Film resistance relative to the reference, from Nu ∝ Re^n·Pr^n_Pr, h = Nu·k/D (D21).

    (1/h)/(1/h_ref) at equal mass flow = (μ/μ_ref)^(n − n_Pr)·(c_p/c_p,ref)^(−n_Pr)·
    (k/k_ref)^(n_Pr − 1).

    Args:
        p, p_ref: ``props`` dicts (``mu`` [Pa·s], ``cp`` [J/(kg·K)], ``k`` [W/(m·K)]) at the
            stream mean and at the reference.
        n: Reynolds exponent [-] (``cdu.UA_flow_exponent``).
        n_Pr: Prandtl exponent [-] (``cdu.Pr_exponent``).

    Returns:
        resistance factor [-]; exactly 1 when p equals p_ref.
    """
    return ((p["mu"] / p_ref["mu"]) ** (n - n_Pr) * (p["cp"] / p_ref["cp"]) ** (-n_Pr)
            * (p["k"] / p_ref["k"]) ** (n_Pr - 1))


def cdu_hx(T_tcs_in_C: float, T_fws_in_C: float, m_tcs_kgs: float, m_fws_kgs: float,
           props_tcs: dict, props_fws: dict, sized: dict, cfg: dict) -> dict:
    """CDU duty and outlet temperatures at off-design flows and temperatures (SPEC §5.5; D20, D21).

    1/UA = (1/(2·UA_ref))·[(ṁ_h,ref/ṁ_h)^n·f_h + (ṁ_c,ref/ṁ_c)^n·f_c]/φ_UA, with the film
    factors f = ``film_factor`` (μ, c_p, k at the stream mean vs the design stream means; D21);
    NTU = UA/C_min; Q = ε·C_min·(T_tcs,in − T_fws,in). Outlets from the exact enthalpy
    inverse, h(T_out) = h(T_in) ∓ Q/ṁ, so both sides balance Q to round-off.

    Args:
        T_tcs_in_C: TCS inlet = rack return T_tcs_ret [°C].
        T_fws_in_C: FWS inlet = T_fws_sup [°C].
        m_tcs_kgs, m_fws_kgs: mass flows [kg/s], > 0.
        props_tcs, props_fws: ``props_mean`` dicts of each stream (lagged by ``solve_rack``):
            ``cp_cal`` [J/(kg·K)] > 0 is the caloric c_p (enthalpy secant, D20); ``mu``, ``cp``,
            ``k`` at the stream mean set the film factor (D21).
        sized: ``size_cdu`` output.
        cfg: full config (``cdu``: ``UA_flow_exponent``, ``Pr_exponent``, ``phi_UA`` in
            (0, 1], ``Cr_equal_tol``; ``hydraulics.tcs_fluid``, ``fws_fluid``).

    Returns:
        dict with ``Q_W`` [W], ``eps``, ``NTU``, ``C_r`` [-], ``UA_WK``, ``C_tcs_WK``,
        ``C_fws_WK`` [W/K], ``T_tcs_out_C``, ``T_fws_out_C`` [°C], ``film_tcs``, ``film_fws``
        [-] (film factors, D21).

    Raises:
        ValueError: non-positive flow or c_p, φ_UA outside (0, 1].
        PropertyRangeError: an outlet outside the property table.
    """
    cdu = cfg["cdu"]
    phi = cdu["phi_UA"]
    cp_tcs_JkgK, cp_fws_JkgK = props_tcs["cp_cal"], props_fws["cp_cal"]
    if not (m_tcs_kgs > 0 and m_fws_kgs > 0 and cp_tcs_JkgK > 0 and cp_fws_JkgK > 0
            and 0 < phi <= 1):
        raise ValueError(f"cdu_hx: need positive flows and c_p and 0 < phi_UA <= 1, got "
                         f"{m_tcs_kgs}, {m_fws_kgs}, {cp_tcs_JkgK}, {cp_fws_JkgK}, {phi}")
    n, n_Pr = cdu["UA_flow_exponent"], cdu["Pr_exponent"]
    f_t = film_factor(props_tcs, sized["props_ref_tcs"], n, n_Pr)
    f_f = film_factor(props_fws, sized["props_ref_fws"], n, n_Pr)
    UA_WK = (2 * sized["UA_ref_WK"] * phi
             / ((sized["m_tcs_ref_kgs"] / m_tcs_kgs) ** n * f_t
                + (sized["m_fws_ref_kgs"] / m_fws_kgs) ** n * f_f))
    C_t, C_f = m_tcs_kgs * cp_tcs_JkgK, m_fws_kgs * cp_fws_JkgK
    C_min, C_r = min(C_t, C_f), min(C_t, C_f) / max(C_t, C_f)
    NTU = UA_WK / C_min
    eps = eps_counterflow(NTU, C_r, cdu["Cr_equal_tol"])
    Q_W = eps * C_min * (T_tcs_in_C - T_fws_in_C)
    tcs, fws = cfg["hydraulics"]["tcs_fluid"], cfg["fws_fluid"]
    return {
        "Q_W": Q_W, "eps": eps, "NTU": NTU, "C_r": C_r, "UA_WK": UA_WK,
        "C_tcs_WK": C_t, "C_fws_WK": C_f, "film_tcs": f_t, "film_fws": f_f,
        "T_tcs_out_C": enthalpy_inv(tcs, enthalpy(tcs, T_tcs_in_C) - Q_W / m_tcs_kgs),
        "T_fws_out_C": enthalpy_inv(fws, enthalpy(fws, T_fws_in_C) + Q_W / m_fws_kgs),
    }
