function out = fws_operating_point(V_fws_m3s, pump_params, cfg)
%FWS_OPERATING_POINT FWS pump speed that delivers the requested flow (SPEC §5.4; D17).
%   out = dcct.fws_operating_point(V_fws_m3s, pump_params, cfg)
%
%   On the FWS loop the flow is the decision variable (V_fws_frac x v_fws_design_lpm), so the
%   speed is solved for. With dp_sys = c*V^2 the balance a0*s^2 - a2*V^2 = c*V^2 gives
%   s_fws = V*sqrt((a2 + c)/a0) in closed form (c = dp_ref/V_ref^2). It is exact, so no root
%   find is needed and SPEC §6's bracketed-root rule does not apply. s_fws outside C7
%   ([0.3, 1]) is not an error: C7 is a feasibility flag (SPEC §5.8).
%
%   Inputs:
%     V_fws_m3s    FWS flow [m^3/s], > 0 and finite
%     pump_params  dcct.size_fws_pump output
%     cfg          full config (pump, fws_pump, v_fws_design_lpm)
%
%   Output: dcct.pump fields (dp_pump_Pa [Pa], eta_pump [-], W_pump_W [W]) plus s_fws [-],
%     dp_sys_Pa [Pa], V_fws_m3s [m^3/s].
%   Errors: dcct:fws_operating_point:badInput (V_fws_m3s not > 0 or not finite).
%   Python twin: dcct.physics.pump.fws_operating_point.
    if ~(V_fws_m3s > 0 && isfinite(V_fws_m3s))
        error('dcct:fws_operating_point:badInput', ...
            'fws_operating_point: V_fws_m3s must be > 0 and finite, got %g', V_fws_m3s);
    end
    c_Pas2m6 = cfg.fws_pump.dp_sys_design_Pa / dcct.lpm_to_m3s(cfg.v_fws_design_lpm)^2;
    s_fws = V_fws_m3s * sqrt((pump_params.a2_Pas2m6 + c_Pas2m6) / pump_params.a0_Pa);
    out = dcct.pump(V_fws_m3s, s_fws, pump_params, cfg.pump);
    out.s_fws = s_fws;
    out.dp_sys_Pa = dcct.fws_system_dp(V_fws_m3s, cfg);
    out.V_fws_m3s = V_fws_m3s;
end
