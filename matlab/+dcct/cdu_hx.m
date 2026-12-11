function out = cdu_hx(T_tcs_in_C, T_fws_in_C, m_tcs_kgs, m_fws_kgs, props_tcs, props_fws, sized, cfg)
%CDU_HX CDU duty and outlet temperatures at off-design flows and temperatures (SPEC §5.5; D20, D21).
%   out = dcct.cdu_hx(T_tcs_in_C, T_fws_in_C, m_tcs_kgs, m_fws_kgs, props_tcs, props_fws,
%                     sized, cfg)
%
%   1/UA = (1/(2 UA_ref))*[(m_h,ref/m_h)^n f_h + (m_c,ref/m_c)^n f_c]/phi_UA, with the film
%   factors f = dcct.film_factor (mu, cp, k at the stream mean vs the design stream means; D21);
%   NTU = UA/C_min; Q = eps C_min (T_tcs,in - T_fws,in). Outlets from the exact enthalpy inverse,
%   h(T_out) = h(T_in) -/+ Q/m_dot, so both sides balance Q to round-off.
%
%   Inputs:
%     T_tcs_in_C               TCS inlet = rack return T_tcs_ret [degC]
%     T_fws_in_C               FWS inlet = T_fws_sup [degC]
%     m_tcs_kgs, m_fws_kgs     mass flows [kg/s], > 0
%     props_tcs, props_fws     dcct.props_mean structs of each stream (lagged by
%                              dcct.solve_rack): cp_cal [J/(kg K)] > 0 is the caloric cp
%                              (enthalpy secant, D20); mu, cp, k at the stream mean set the film
%                              factor (D21)
%     sized                    dcct.size_cdu output
%     cfg                      full config (cdu: UA_flow_exponent, Pr_exponent, phi_UA in
%                              (0, 1], Cr_equal_tol; hydraulics.tcs_fluid, fws_fluid)
%   Output struct fields: Q_W [W]; eps, NTU, C_r [-]; UA_WK, C_tcs_WK, C_fws_WK [W/K];
%     T_tcs_out_C, T_fws_out_C [degC]; film_tcs, film_fws [-] (film factors, D21).
%   Errors: dcct:cdu_hx:badInput; dcct:props:outOfRange.
%   Python twin: dcct.physics.cdu_hx.cdu_hx.
    cdu = cfg.cdu;
    phi = cdu.phi_UA;
    cp_tcs_JkgK = props_tcs.cp_cal;
    cp_fws_JkgK = props_fws.cp_cal;
    if ~(m_tcs_kgs > 0 && m_fws_kgs > 0 && cp_tcs_JkgK > 0 && cp_fws_JkgK > 0 ...
            && phi > 0 && phi <= 1)
        error('dcct:cdu_hx:badInput', ...
            'cdu_hx: need positive flows and c_p and 0 < phi_UA <= 1, got %g, %g, %g, %g, %g', ...
            m_tcs_kgs, m_fws_kgs, cp_tcs_JkgK, cp_fws_JkgK, phi);
    end
    n = cdu.UA_flow_exponent;
    n_Pr = cdu.Pr_exponent;
    f_t = dcct.film_factor(props_tcs, sized.props_ref_tcs, n, n_Pr);
    f_f = dcct.film_factor(props_fws, sized.props_ref_fws, n, n_Pr);
    UA_WK = 2 * sized.UA_ref_WK * phi ...
        / ((sized.m_tcs_ref_kgs / m_tcs_kgs)^n * f_t + (sized.m_fws_ref_kgs / m_fws_kgs)^n * f_f);
    C_t = m_tcs_kgs * cp_tcs_JkgK;
    C_f = m_fws_kgs * cp_fws_JkgK;
    C_min = min(C_t, C_f);
    C_r = min(C_t, C_f) / max(C_t, C_f);
    NTU = UA_WK / C_min;
    eps = dcct.eps_counterflow(NTU, C_r, cdu.Cr_equal_tol);
    Q_W = eps * C_min * (T_tcs_in_C - T_fws_in_C);
    tcs = cfg.hydraulics.tcs_fluid;
    fws = cfg.fws_fluid;
    out.Q_W = Q_W;
    out.eps = eps;
    out.NTU = NTU;
    out.C_r = C_r;
    out.UA_WK = UA_WK;
    out.C_tcs_WK = C_t;
    out.C_fws_WK = C_f;
    out.film_tcs = f_t;
    out.film_fws = f_f;
    out.T_tcs_out_C = dcct.enthalpy_inv(tcs, dcct.enthalpy(tcs, T_tcs_in_C) - Q_W / m_tcs_kgs);
    out.T_fws_out_C = dcct.enthalpy_inv(fws, dcct.enthalpy(fws, T_fws_in_C) + Q_W / m_fws_kgs);
end
