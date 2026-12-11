function out = size_cdu(cfg)
%SIZE_CDU UA_ref from the CDU design point (SPEC §5.5, Appendix A; decisions.md D20).
%   out = dcct.size_cdu(cfg)
%
%   Design: Q_design (120 kW), TCS design.v_tcs_lpm (180 L/min) of PG25 at cdu.T_props_tcs_C,
%   FWS v_fws_design_lpm (150 L/min) of water at cdu.T_props_fws_C, T_fws_sup =
%   design.T_fws_sup_C, approach T_tcs_sup - T_fws_sup = cdu_approach_K. Point properties, as
%   Appendix A (a design calculation, not the loop). eps = Q/(C_min (T_tcs_ret - T_fws_sup)),
%   NTU = ln((1 - eps C_r)/(1 - eps))/(1 - C_r) (eps/(1 - eps) if balanced), UA_ref = NTU C_min.
%   The film-property references (D21) are the properties at the two stream means of this
%   design point, (T_tcs_sup + T_tcs_ret)/2 and (T_fws_sup + T_fws_ret)/2; they do not enter
%   the sizing.
%
%   Input: cfg  full config (design, cdu, cdu_approach_K, v_fws_design_lpm,
%               hydraulics.tcs_fluid, fws_fluid, rack powers)
%   Output struct fields: UA_ref_WK [W/K]; m_tcs_ref_kgs, m_fws_ref_kgs [kg/s]; C_tcs_WK,
%     C_fws_WK [W/K]; C_r, eps, NTU [-]; Q_W [W]; T_fws_sup_C, T_tcs_sup_C, T_tcs_ret_C,
%     T_fws_ret_C, T_ref_tcs_C, T_ref_fws_C [degC]; props_ref_tcs, props_ref_fws (dcct.props
%     structs at the stream means; D21).
%   Errors: dcct:size_cdu:badDesign (eps outside (0, 1)).
%   Python twin: dcct.physics.cdu_hx.size_cdu.
    cdu = cfg.cdu;
    design = cfg.design;
    Q_W = dcct.design_heat_W(cfg);
    pt = dcct.props(cfg.hydraulics.tcs_fluid, cdu.T_props_tcs_C);
    pw = dcct.props(cfg.fws_fluid, cdu.T_props_fws_C);
    m_t = pt.rho * dcct.lpm_to_m3s(design.v_tcs_lpm);
    m_f = pw.rho * dcct.lpm_to_m3s(cfg.v_fws_design_lpm);
    C_t = m_t * pt.cp;
    C_f = m_f * pw.cp;
    T_fws_sup_C = design.T_fws_sup_C;
    T_tcs_sup_C = T_fws_sup_C + cfg.cdu_approach_K;
    T_tcs_ret_C = T_tcs_sup_C + Q_W / C_t;
    C_min = min(C_t, C_f);
    C_r = min(C_t, C_f) / max(C_t, C_f);
    eps = Q_W / (C_min * (T_tcs_ret_C - T_fws_sup_C));
    if ~(eps > 0 && eps < 1)
        error('dcct:size_cdu:badDesign', 'size_cdu: design point needs eps = %g outside (0, 1)', eps);
    end
    if abs(1 - C_r) < cdu.Cr_equal_tol
        NTU = eps / (1 - eps);
    else
        NTU = log((1 - eps * C_r) / (1 - eps)) / (1 - C_r);
    end
    out.UA_ref_WK = NTU * C_min;
    out.m_tcs_ref_kgs = m_t;
    out.m_fws_ref_kgs = m_f;
    out.C_tcs_WK = C_t;
    out.C_fws_WK = C_f;
    out.C_r = C_r;
    out.eps = eps;
    out.NTU = NTU;
    out.Q_W = Q_W;
    out.T_fws_sup_C = T_fws_sup_C;
    out.T_tcs_sup_C = T_tcs_sup_C;
    out.T_tcs_ret_C = T_tcs_ret_C;
    out.T_fws_ret_C = T_fws_sup_C + Q_W / C_f;
    out.T_ref_tcs_C = (T_tcs_sup_C + T_tcs_ret_C) / 2;
    out.T_ref_fws_C = (T_fws_sup_C + out.T_fws_ret_C) / 2;
    out.props_ref_tcs = dcct.props(cfg.hydraulics.tcs_fluid, out.T_ref_tcs_C);
    out.props_ref_fws = dcct.props(cfg.fws_fluid, out.T_ref_fws_C);
end
