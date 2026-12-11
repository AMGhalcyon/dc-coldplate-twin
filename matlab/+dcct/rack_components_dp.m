function out = rack_components_dp(V_tcs_m3s, cfg, fluids)
%RACK_COMPONENTS_DP Dp of the fixed loop components (everything except the plates), SPEC §5.4.
%   out = dcct.rack_components_dp(V_tcs_m3s, cfg, fluids)
%
%   Manifolds, CDU HX (TCS side) and filter carry V_tcs; tray piping/QDs carry V_tcs/n_trays.
%   V_tcs is measured at the supply density; each component sees V_tcs*rho_sup/rho_tcs at its
%   own properties (one mass flow, D20). Viscosity and density ratios use fluids.tcs against
%   hydraulics.tcs_fluid at T_mu_ref_C, where the dp_ref values hold (D19).
%
%   Inputs:
%     V_tcs_m3s  TCS loop flow at the supply density [m^3/s], >= 0
%     cfg        full config (n_trays, hydraulics)
%     fluids     sup: dcct.props struct at the TCS supply; tcs: the lumped components' fluid
%                (loop mean temperature in dcct.solve_rack)
%
%   Output struct fields [Pa]: dp_manifolds_Pa, dp_cdu_hx_Pa, dp_filter_Pa, dp_tray_piping_Pa,
%     and their sum dp_components_Pa.
%   Errors: dcct:component_dp:badInput (negative flow).
%   Python twin: dcct.physics.hydraulics.rack_components_dp.
    hyd = cfg.hydraulics;
    tcs = fluids.tcs;
    ref = dcct.props(hyd.tcs_fluid, hyd.T_mu_ref_C);
    f = {tcs.mu, ref.mu, tcs.rho, ref.rho};
    % One mass flow (D20). Ratio first: equal properties give V_m3s == V_tcs_m3s bit for bit.
    V_m3s = V_tcs_m3s * (fluids.sup.rho / tcs.rho);
    V_tray_m3s = V_m3s / cfg.n_trays;
    out.dp_manifolds_Pa = dcct.component_dp(V_m3s, hyd.manifolds, f{:});
    out.dp_cdu_hx_Pa = dcct.component_dp(V_m3s, hyd.cdu_hx_tcs, f{:});
    out.dp_filter_Pa = dcct.component_dp(V_m3s, hyd.filter, f{:});
    out.dp_tray_piping_Pa = dcct.component_dp(V_tray_m3s, hyd.tray_piping, f{:});
    out.dp_components_Pa = out.dp_manifolds_Pa + out.dp_cdu_hx_Pa + out.dp_filter_Pa ...
        + out.dp_tray_piping_Pa;
end
