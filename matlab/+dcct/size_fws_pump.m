function out = size_fws_pump(cfg)
%SIZE_FWS_PUMP FWS pump curve coefficients from the sizing point (SPEC §5.4; decisions.md D17).
%   out = dcct.size_fws_pump(cfg)
%
%   Same rule as dcct.size_pump: dp_sp = fws_system_dp(V_sp), V_sp = fws_pump.V_sizing_lpm
%   (180 L/min = 1.2 x 150, so SPEC §9's V_fws_frac = 1.2 is reached at s = 1);
%   a0 = pump.shutoff_ratio*dp_sp, a2 = (a0 - dp_sp)/V_sp^2. V_BEP = V_sp (owner, D17).
%   Output field names match dcct.size_pump so dcct.pump works unchanged; V_design_m3s and
%   dp_design_Pa hold the sizing point (the TCS pump's naming). Logs a0 and a2.
%
%   Inputs:
%     cfg  full config (fws_pump, v_fws_design_lpm, pump.shutoff_ratio)
%
%   Output struct fields: a0_Pa [Pa], a2_Pas2m6 [Pa/(m^3/s)^2], V_BEP_m3s, V_design_m3s
%     [m^3/s], dp_design_Pa [Pa].
%   Python twin: dcct.physics.pump.size_fws_pump.
    V_sp_m3s = dcct.lpm_to_m3s(cfg.fws_pump.V_sizing_lpm);
    dp_sp_Pa = dcct.fws_system_dp(V_sp_m3s, cfg);
    a0_Pa = cfg.pump.shutoff_ratio * dp_sp_Pa;
    a2_Pas2m6 = (a0_Pa - dp_sp_Pa) / V_sp_m3s^2;
    fprintf('size_fws_pump: a0 = %.6g Pa, a2 = %.6g Pa/(m3/s)^2 (sizing %.4g L/min at %.6g Pa)\n', ...
        a0_Pa, a2_Pas2m6, cfg.fws_pump.V_sizing_lpm, dp_sp_Pa);
    out.a0_Pa = a0_Pa;
    out.a2_Pas2m6 = a2_Pas2m6;
    out.V_BEP_m3s = V_sp_m3s;
    out.V_design_m3s = V_sp_m3s;
    out.dp_design_Pa = dp_sp_Pa;
end
