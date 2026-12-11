function out = coldplate(plate, fluid, V_plate_m3s)
%COLDPLATE Thermal resistances and pressure drop of one cold plate (SPEC §5.2, E1-E6, E10).
%   out = dcct.coldplate(plate, fluid, V_plate_m3s)
%
%   Inputs:
%     plate        cfg.plate: W_m, L_m, w_c_m, w_f_m, H_c_m [m]; k_s_WmK [W/(m K)];
%                  nu_model ('hausen' | 'fully_developed'); K_plate [-]; d_port_m [m];
%                  Re_laminar_max, Re_turbulent_min [-]
%     fluid        dcct.props / dcct.props_mean output: rho [kg/m^3], cp [J/(kg K)] (Pr),
%                  cp_cal [J/(kg K)] (R_cal, D20), k [W/(m K)], mu [Pa s]
%     V_plate_m3s  volumetric flow through this plate [m^3/s], > 0
%
%   Output struct fields:
%     E1   N_ch [-], A_ch_m2 [m^2], D_h_m [m], alpha [-]
%     E2   v_ms [m/s], Re, Pr, Gz [-]
%     E3   fRe_fanning, f_fanning (Fanning), Nu_fd [-]
%     E4   Nu [-], h_Wm2K [W/(m^2 K)]
%     E5   m_fin_perm [1/m], eta_fin [-], A_eff_m2 [m^2]
%     E6   m_dot_kgs [kg/s], R_conv_KW, R_cal_KW [K/W] (R_cal referenced to the inlet)
%     E10  v_port_ms [m/s], dp_channels_Pa, dp_ports_Pa, dp_plate_Pa [Pa]
%     regime_flag  'laminar' | 'transitional'
%
%   Errors: dcct:coldplate:badFlow, dcct:coldplate:badNuModel, dcct:coldplate:turbulent
%   (turbulent correlations not implemented; decisions.md D8).
%   Properties are passed in; evaluating them at the mean bulk temperature (SPEC §6) is the
%   caller's job. Python twin: dcct.physics.coldplate.coldplate (same field names).
    if ~(V_plate_m3s > 0)
        error('dcct:coldplate:badFlow', 'coldplate: V_plate_m3s must be > 0, got %g', V_plate_m3s);
    end
    if ~any(strcmp(plate.nu_model, {'hausen', 'fully_developed'}))
        error('dcct:coldplate:badNuModel', ...
            'coldplate: nu_model must be ''hausen'' or ''fully_developed'', got ''%s''', plate.nu_model);
    end

    out = geometry(plate);
    out = merge(out, flow(plate, fluid, V_plate_m3s, out));
    out.regime_flag = regime(plate, out.Re);
    out = merge(out, heat_transfer(plate, fluid, V_plate_m3s, out));
    out = merge(out, pressure_drop(plate, fluid, V_plate_m3s, out));
end

function g = geometry(plate)
% E1: channel count, cross-section, hydraulic diameter, aspect ratio.
    % E1 guard: W/(w_c+w_f) is an exact integer for typical geometries (0.060/0.0005 = 120),
    % and round-off must not floor it to 119. Numerical, not physical (decisions.md D10).
    N_CH_FLOOR_TOL = 1e-9;
    w_c = plate.w_c_m;
    H_c = plate.H_c_m;
    g.N_ch = floor(plate.W_m / (w_c + plate.w_f_m) + N_CH_FLOOR_TOL);
    g.A_ch_m2 = w_c * H_c;
    g.D_h_m = 2 * w_c * H_c / (w_c + H_c);
    g.alpha = min(w_c, H_c) / max(w_c, H_c);
end

function f = flow(plate, fluid, V_plate_m3s, g)
% E2: channel velocity, Re, Pr, Gz.
    f.v_ms = V_plate_m3s / (g.N_ch * g.A_ch_m2);
    f.Re = fluid.rho * f.v_ms * g.D_h_m / fluid.mu;
    f.Pr = fluid.cp * fluid.mu / fluid.k;
    f.Gz = g.D_h_m / plate.L_m * f.Re * f.Pr;
end

function flag = regime(plate, Re)
% SPEC §5.2 regime guard (laminar only, decisions.md D8).
    if Re > plate.Re_turbulent_min
        error('dcct:coldplate:turbulent', ...
            ['coldplate: Re = %.1f > %g is turbulent; turbulent correlations ' ...
             '(Gnielinski/Petukhov) are not implemented'], Re, plate.Re_turbulent_min);
    end
    if Re >= plate.Re_laminar_max
        flag = 'transitional';
    else
        flag = 'laminar';
    end
end

function t = heat_transfer(plate, fluid, V_plate_m3s, s)
% E3-E6: Nu, h, fin efficiency, effective area, R_conv, R_cal.
    [t.fRe_fanning, t.Nu_fd] = dcct.shah_london(s.alpha);
    t.f_fanning = t.fRe_fanning / s.Re;
    t.Nu = t.Nu_fd;
    if strcmp(plate.nu_model, 'hausen')
        t.Nu = t.Nu_fd + 0.0668 * s.Gz / (1 + 0.04 * s.Gz^(2/3));
    end
    t.h_Wm2K = t.Nu * fluid.k / s.D_h_m;

    H_c = plate.H_c_m;
    t.m_fin_perm = sqrt(2 * t.h_Wm2K / (plate.k_s_WmK * plate.w_f_m));
    t.eta_fin = tanh(t.m_fin_perm * H_c) / (t.m_fin_perm * H_c);
    t.A_eff_m2 = s.N_ch * plate.L_m * (plate.w_c_m + 2 * t.eta_fin * H_c);

    t.m_dot_kgs = fluid.rho * V_plate_m3s;
    t.R_conv_KW = 1 / (t.h_Wm2K * t.A_eff_m2);
    % Caloric term: cp_cal is the enthalpy secant over the plate (D20); = cp from props.
    t.R_cal_KW = 1 / (t.m_dot_kgs * fluid.cp_cal);
end

function d = pressure_drop(plate, fluid, V_plate_m3s, s)
% E10: Darcy form with Fanning f (hence 4 f_F), plus lumped ports/plenums.
    rho = fluid.rho;
    d.v_port_ms = V_plate_m3s / (pi * plate.d_port_m^2 / 4);
    d.dp_channels_Pa = 4 * s.f_fanning * plate.L_m / s.D_h_m * rho * s.v_ms^2 / 2;
    d.dp_ports_Pa = plate.K_plate * rho * d.v_port_ms^2 / 2;
    d.dp_plate_Pa = d.dp_channels_Pa + d.dp_ports_Pa;
end

function a = merge(a, b)
    names = fieldnames(b);
    for i = 1:numel(names)
        a.(names{i}) = b.(names{i});
    end
end
