function Q_W = design_heat_W(cfg)
%DESIGN_HEAT_W Rack design heat Q_design = n_trays*(gpus*TDP + cpus*P_cpu) + Q_other (SPEC §4).
%   Q_W = dcct.design_heat_W(cfg)
%
%   Shared by dcct.size_pump, dcct.size_cdu and dcct.size_drycooler (120 kW for the reference
%   rack).
%
%   Input:  cfg  full config (n_trays, gpus_per_tray, gpu_tdp_W, cpus_per_tray, cpu_power_W [W],
%                q_other_liquid_W [W])
%   Output: Q_W  design heat [W]
%   Python twin: dcct.physics.pump.design_heat_W.
    Q_W = cfg.n_trays * (cfg.gpus_per_tray * cfg.gpu_tdp_W ...
        + cfg.cpus_per_tray * cfg.cpu_power_W) + cfg.q_other_liquid_W;
end
