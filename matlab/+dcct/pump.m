function out = pump(V_m3s, s, pump_params, pump_cfg)
%PUMP Pump head, efficiency and power at flow V and speed fraction s (SPEC §5.4).
%   out = dcct.pump(V_m3s, s, pump_params, pump_cfg)
%
%   dp = a0*s^2 - a2*V^2 (affinity laws, closed loop, no static head);
%   eta = eta_max*[1 - ((V/s - V_BEP)/V_BEP)^2], clipped at eta_min; W = V*dp/(eta*eta_motor).
%
%   Inputs:
%     V_m3s        flow [m^3/s], >= 0
%     s            speed fraction [-], > 0
%     pump_params  dcct.size_pump output
%     pump_cfg     cfg.pump (eta_max, eta_min, eta_motor_vfd [-])
%
%   Output struct fields: dp_pump_Pa [Pa], eta_pump [-], W_pump_W [W] (electrical).
%   Errors: dcct:pump:badInput (s <= 0 or V < 0).
%   Python twin: dcct.physics.pump.pump.
    if ~(s > 0 && V_m3s >= 0)
        error('dcct:pump:badInput', 'pump: need s > 0 and V_m3s >= 0, got %g, %g', s, V_m3s);
    end
    dp_Pa = pump_params.a0_Pa * s^2 - pump_params.a2_Pas2m6 * V_m3s^2;
    q = (V_m3s / s - pump_params.V_BEP_m3s) / pump_params.V_BEP_m3s;
    eta = max(pump_cfg.eta_max * (1 - q^2), pump_cfg.eta_min);
    out.dp_pump_Pa = dp_Pa;
    out.eta_pump = eta;
    out.W_pump_W = V_m3s * dp_Pa / (eta * pump_cfg.eta_motor_vfd);
end
