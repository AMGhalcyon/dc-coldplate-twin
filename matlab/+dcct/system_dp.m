function out = system_dp(V_tcs_m3s, cfg, fluids)
%SYSTEM_DP TCS system curve: fixed components plus one tray's branch dp (trays identical, §4).
%   out = dcct.system_dp(V_tcs_m3s, cfg, fluids)
%
%   Inputs:
%     V_tcs_m3s  TCS loop flow [m^3/s], >= 0
%     cfg        full config
%     fluids     sup (TCS supply = tray inlet; V_tcs is measured at its density), tcs (lumped
%                components) and gpu/cpu (per series position) dcct.props structs
%
%   Output: dcct.rack_components_dp fields plus dp_branch_Pa, dp_total_Pa [Pa], V_tray_m3s,
%     V_gpu_branch_m3s, V_cpu_branch_m3s [m^3/s], n_gpu_branches, split_iterations [-].
%   Errors: from dcct.component_dp / dcct.branch_network.
%   Python twin: dcct.physics.hydraulics.system_dp.
    out = dcct.rack_components_dp(V_tcs_m3s, cfg, fluids);
    V_tray_m3s = V_tcs_m3s / cfg.n_trays;
    br = dcct.branch_network(V_tray_m3s, cfg, fluids);
    out.dp_branch_Pa = br.dp_branch_Pa;
    out.dp_total_Pa = out.dp_components_Pa + br.dp_branch_Pa;
    out.V_tray_m3s = V_tray_m3s;
    out.V_gpu_branch_m3s = br.V_gpu_branch_m3s;
    out.V_cpu_branch_m3s = br.V_cpu_branch_m3s;
    out.n_gpu_branches = br.n_gpu_branches;
    out.split_iterations = br.iterations;
end
