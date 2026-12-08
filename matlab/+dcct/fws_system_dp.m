function dp_Pa = fws_system_dp(V_fws_m3s, cfg)
%FWS_SYSTEM_DP FWS system curve, single quadratic (SPEC §5.4; decisions.md D17).
%   dp_Pa = dcct.fws_system_dp(V_fws_m3s, cfg)
%
%   dp_sys = dp_ref*(V/V_ref)^2, dp_ref = fws_pump.dp_sys_design_Pa, V_ref = v_fws_design_lpm.
%
%   Inputs:
%     V_fws_m3s  FWS flow [m^3/s], >= 0
%     cfg        full config (v_fws_design_lpm [L/min], fws_pump.dp_sys_design_Pa [Pa])
%
%   Output: dp_Pa system pressure drop [Pa].
%   Errors: dcct:fws_system_dp:badInput (negative or NaN flow).
%   Python twin: dcct.physics.pump.fws_system_dp.
    if ~(V_fws_m3s >= 0)
        error('dcct:fws_system_dp:badInput', ...
            'fws_system_dp: V_fws_m3s must be >= 0, got %g', V_fws_m3s);
    end
    dp_Pa = cfg.fws_pump.dp_sys_design_Pa * (V_fws_m3s / dcct.lpm_to_m3s(cfg.v_fws_design_lpm))^2;
end
