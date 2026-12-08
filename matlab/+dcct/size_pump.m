function out = size_pump(cfg, fluids)
%SIZE_PUMP Pump curve coefficients from the design point (SPEC §5.4; decisions.md D15).
%   out = dcct.size_pump(cfg, fluids)
%
%   Q_design = n_trays*(gpus*TDP + cpus*P_cpu) + Q_other; V_design = flow ratio at s = 1 times
%   Q_design; dp_design = system_dp(V_design). Shut-off dp a0 = shutoff_ratio*dp_design, and
%   a2 = (a0 - dp_design)/V_design^2 so that the s = 1 curve passes through the design point.
%   Best-efficiency flow V_BEP = V_design (ASSUMED). Logs a0 and a2.
%
%   Inputs:
%     cfg     full config (rack counts and powers, design_flow_lpm_per_kW_full_speed,
%             pump.shutoff_ratio, hydraulics)
%     fluids  dcct.system_dp fluids, evaluated by the caller at pump.T_size_C
%
%   Output struct fields: a0_Pa [Pa], a2_Pas2m6 [Pa/(m^3/s)^2], V_BEP_m3s, V_design_m3s
%     [m^3/s], dp_design_Pa [Pa], Q_design_W [W].
%   Errors: dcct:size_pump:badInput (shutoff_ratio <= 1: a2 <= 0, no run-out flow).
%   Python twin: dcct.physics.pump.size_pump.
    if ~(cfg.pump.shutoff_ratio > 1)
        error('dcct:size_pump:badInput', 'size_pump: pump.shutoff_ratio must be > 1, got %g', ...
            cfg.pump.shutoff_ratio);
    end
    W_PER_KW = 1000;
    Q_design_W = cfg.n_trays * (cfg.gpus_per_tray * cfg.gpu_tdp_W ...
        + cfg.cpus_per_tray * cfg.cpu_power_W) + cfg.q_other_liquid_W;
    V_design_lpm = cfg.design_flow_lpm_per_kW_full_speed * Q_design_W / W_PER_KW;
    V_design_m3s = dcct.lpm_to_m3s(V_design_lpm);
    dp_design_Pa = dcct.system_dp(V_design_m3s, cfg, fluids).dp_total_Pa;
    a0_Pa = cfg.pump.shutoff_ratio * dp_design_Pa;
    a2_Pas2m6 = (a0_Pa - dp_design_Pa) / V_design_m3s^2;
    fprintf('size_pump: a0 = %.6g Pa, a2 = %.6g Pa/(m3/s)^2 (design %.4g L/min at %.6g Pa)\n', ...
        a0_Pa, a2_Pas2m6, V_design_lpm, dp_design_Pa);
    out.a0_Pa = a0_Pa;
    out.a2_Pas2m6 = a2_Pas2m6;
    out.V_BEP_m3s = V_design_m3s;
    out.V_design_m3s = V_design_m3s;
    out.dp_design_Pa = dp_design_Pa;
    out.Q_design_W = Q_design_W;
end
