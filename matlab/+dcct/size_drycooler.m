function out = size_drycooler(cfg)
%SIZE_DRYCOOLER UA_dc,rated from the dry-cooler design point (SPEC §5.6, Appendix A).
%   out = dcct.size_drycooler(cfg)
%
%   At s_fan = 1: Q_design, FWS v_fws_design_lpm of water at cdu.T_props_fws_C (as size_cdu;
%   Appendix A's C_r = 0.867 needs them), water out design.T_fws_sup_C, water in = out + Q/C_w,
%   air in design.T_air_in_C, air rise design.dT_air_K (C_air = Q/dT_air).
%   eps = Q/(C_min (T_w,in - T_air,in)); NTU by bracketed root on [0, drycooler.NTU_max].
%   W_fan,rated = dry_cooler_fan_power_frac * Q.
%
%   Input: cfg  full config.
%   Output struct fields: UA_rated_WK, C_air_rated_WK, C_w_WK [W/K]; W_fan_rated_W, Q_W [W];
%     eps, NTU, C_r [-]; T_w_in_C, T_w_out_C, T_air_in_C [degC]; iterations [-].
%   Errors: dcct:size_drycooler:unreachable; dcct:size_drycooler:noConvergence.
%   Python twin: dcct.physics.drycooler.size_drycooler.
    design = cfg.design;
    dc = cfg.drycooler;
    Q_W = dcct.design_heat_W(cfg);
    pw = dcct.props(cfg.fws_fluid, cfg.cdu.T_props_fws_C);
    C_w = pw.rho * dcct.lpm_to_m3s(cfg.v_fws_design_lpm) * pw.cp;
    C_air = Q_W / design.dT_air_K;
    T_w_out_C = design.T_fws_sup_C;
    T_w_in_C = T_w_out_C + Q_W / C_w;
    C_min = min(C_w, C_air);
    C_r = min(C_w, C_air) / max(C_w, C_air);
    eps_ = Q_W / (C_min * (T_w_in_C - design.T_air_in_C));
    if ~(eps_ > 0 && eps_ < dcct.eps_crossflow_unmixed(dc.NTU_max, C_r))
        error('dcct:size_drycooler:unreachable', ...
            'size_drycooler: eps = %g not reachable for NTU in [0, %g]', eps_, dc.NTU_max);
    end
    [NTU, iterations] = brent_root(@(n) dcct.eps_crossflow_unmixed(n, C_r) - eps_, ...
        0, dc.NTU_max, dc.tol_dimless, dc.max_iter, 'size_drycooler');
    out.UA_rated_WK = NTU * C_min;
    out.C_air_rated_WK = C_air;
    out.C_w_WK = C_w;
    out.W_fan_rated_W = cfg.dry_cooler_fan_power_frac * Q_W;
    out.Q_W = Q_W;
    out.eps = eps_;
    out.NTU = NTU;
    out.C_r = C_r;
    out.T_w_in_C = T_w_in_C;
    out.T_w_out_C = T_w_out_C;
    out.T_air_in_C = design.T_air_in_C;
    out.iterations = iterations;
end
