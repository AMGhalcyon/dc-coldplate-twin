function out = solve_rack(inputs, cfg)
%SOLVE_RACK Steady-state operating point of the rack and its plant (SPEC §6, §5.5-5.8; D20).
%   out = dcct.solve_rack(inputs, cfg)
%
%   Fixed point over the TCS loop. Every property temperature is lagged from the previous pass
%   (supply, loop mean, each plate's inlet/outlet, both CDU streams); T_tcs_sup is under-relaxed
%   with solver.omega; converged when every lagged temperature moves less than solver.tol_K.
%   m_tcs = rho(T_tcs_sup) V_tcs is the primary loop variable (V_tcs is measured at the supply =
%   pump = tray inlet, D15/D20). The bypass holds T_fws_sup = T_fws_set (D20), so the FWS side
%   does not feed back and is evaluated once after convergence.
%
%   Inputs:
%     inputs  struct: u [-]; T_amb [degC]; RH_room [-]; T_fws_set [degC]; s_tcs [-] (inside
%             constraints.s_tcs_range); V_fws_frac [-] (x v_fws_design_lpm); R_tim_Kcm2W
%             [K cm^2/W]; phi_UA [-]; gpus_in_series [-]; optional w_class (C3; default
%             constraints.w_class)
%     cfg     full config (inputs override a copy; MATLAB structs are values)
%   Output struct fields: as the Python twin's _outputs (state, powers, pPUE_cool, mode, flags
%     C1-C7, feasible, diagnostics incl. residual_history_K and energy_residuals_W).
%   Errors: dcct:solve_rack:badInput (missing, non-finite or out-of-range input: s_tcs outside
%     C7, u outside [0, 1], RH_room outside (0, 1], V_fws_frac <= 0, gpus_in_series not a whole
%     number >= 1, unknown w_class); dcct:leakage:thermalRunaway; dcct:props:outOfRange (any
%     pass, D20); dcct:solve_rack:notConverged. The Python ConvergenceError carries the residual
%     history (.history); an MException cannot carry data, so here the message gives the
%     iteration count and the last residual only.
%   Python twin: dcct.physics.solve_rack.solve_rack.
    check_inputs(inputs, cfg);
    c = configure(inputs, cfg);
    sized = size_all(cfg);
    fws = fws_flow(inputs, c, sized);
    solver = cfg.solver;
    T0_C = inputs.T_fws_set + cfg.cdu_approach_K;
    state.T_sup = T0_C;
    state.T_ret = T0_C;
    state.T_cdu_out = T0_C;
    state.T_fws_ret = inputs.T_fws_set;
    state.gpu = repmat(T0_C, 1, c.gpus_in_series);
    state.cpu = repmat(T0_C, 1, c.cpus_per_tray);
    history = zeros(1, 0);
    for iteration = 1:solver.max_iter
        sol = loop_pass(state, inputs, c, sized, fws);
        history(end + 1) = max(abs(flat(sol.state) - flat(state))); %#ok<AGROW>
        if history(end) < solver.tol_K
            out = outputs(sol, inputs, c, sized, fws, iteration, history);
            return
        end
        T_sup = state.T_sup + solver.omega * (sol.state.T_sup - state.T_sup);
        state = sol.state;
        state.T_sup = T_sup;
    end
    error('dcct:solve_rack:notConverged', ...
        'solve_rack: no convergence in %d iterations (last residual %.3g K)', ...
        solver.max_iter, history(end));
end

function check_inputs(inputs, cfg)
    required = {'u', 'T_amb', 'RH_room', 'T_fws_set', 's_tcs', 'V_fws_frac', 'R_tim_Kcm2W', ...
        'phi_UA', 'gpus_in_series'};
    missing = required(~isfield(inputs, required));
    if ~isempty(missing)
        error('dcct:solve_rack:badInput', 'solve_rack: missing inputs %s', strjoin(missing, ', '));
    end
    bad = required(cellfun(@(k) ~isfinite(inputs.(k)), required));
    if ~isempty(bad)
        error('dcct:solve_rack:badInput', 'solve_rack: non-finite inputs %s', strjoin(bad, ', '));
    end
    r = cfg.constraints.s_tcs_range;
    if ~(r(1) <= inputs.s_tcs && inputs.s_tcs <= r(2))
        error('dcct:solve_rack:badInput', ['solve_rack: s_tcs = %g is outside C7 [%g, %g]; ' ...
            'the hydraulics are not verified there (decisions.md D15)'], inputs.s_tcs, r(1), r(2));
    end
    if ~(inputs.u >= 0 && inputs.u <= 1 && inputs.V_fws_frac > 0 && inputs.RH_room > 0 ...
            && inputs.RH_room <= 1)
        error('dcct:solve_rack:badInput', ['solve_rack: need 0 <= u <= 1, V_fws_frac > 0 and ' ...
            '0 < RH_room <= 1, got %g, %g, %g'], inputs.u, inputs.V_fws_frac, inputs.RH_room);
    end
    n_s = inputs.gpus_in_series;
    if ~(n_s >= 1 && n_s == round(n_s))
        error('dcct:solve_rack:badInput', ...
            'solve_rack: gpus_in_series must be a whole number >= 1, got %g', n_s);
    end
    if ~isfield(cfg.constraints.w_class_limits_C, w_class_of(inputs, cfg))
        error('dcct:solve_rack:badInput', 'solve_rack: unknown w_class ''%s''', ...
            w_class_of(inputs, cfg));
    end
end

function w = w_class_of(inputs, cfg)
    w = cfg.constraints.w_class;
    if isfield(inputs, 'w_class')
        w = char(inputs.w_class);
    end
end

function c = configure(inputs, cfg)
    c = cfg;
    c.plate.R_tim_Kcm2W = inputs.R_tim_Kcm2W;
    c.gpus_in_series = double(inputs.gpus_in_series);
    c.cdu.phi_UA = inputs.phi_UA;
end

function sized = size_all(cfg)
    % All sizing on the baseline config (pump at pump.T_size_C, topology of cfg; D15).
    p = dcct.props(cfg.hydraulics.tcs_fluid, cfg.pump.T_size_C);
    fluids.sup = p;
    fluids.tcs = p;
    fluids.gpu = repmat(p, 1, cfg.gpus_in_series);
    fluids.cpu = repmat(p, 1, cfg.cpus_per_tray);
    % The sizing functions print a0/a2 (Python logs them at INFO, silent by default); capture that
    % here so a batch is not flooded with one line per call.
    evalc('sized.pump = dcct.size_pump(cfg, fluids);');
    evalc('sized.fws_pump = dcct.size_fws_pump(cfg);');
    sized.cdu = dcct.size_cdu(cfg);
    sized.drycooler = dcct.size_drycooler(cfg);
end

function fws = fws_flow(inputs, c, sized)
    % FWS flow (measured at the CDU inlet, T_fws_set) and its pump (D17).
    fws.V_m3s = inputs.V_fws_frac * dcct.lpm_to_m3s(c.v_fws_design_lpm);
    fws.m_kgs = dcct.props(c.fws_fluid, inputs.T_fws_set).rho * fws.V_m3s;
    fws.op = dcct.fws_operating_point(fws.V_m3s, sized.fws_pump, c);
end

function v = flat(state)
    v = [state.T_sup, state.T_ret, state.T_cdu_out, state.T_fws_ret, state.gpu, state.cpu];
end

function fl = fluids_at(state, c)
    % Lagged properties: supply, loop mean (lumped components), each plate (D20).
    name = c.hydraulics.tcs_fluid;
    fl.sup = dcct.props(name, state.T_sup);
    fl.tcs = dcct.props(name, (state.T_sup + state.T_ret) / 2);
    fl.gpu = chain(name, state.T_sup, state.gpu);
    fl.cpu = chain(name, state.T_sup, state.cpu);
end

function f = chain(name, T_sup, T_outs)
    T_ins = [T_sup, T_outs(1:end - 1)];
    for k = numel(T_outs):-1:1
        f(k) = dcct.props_mean(name, T_ins(k), T_outs(k));
    end
end

function sol = loop_pass(state, inputs, c, sized, fws)
    % One pass of SPEC §6 steps 2-6 at the lagged state; returns the new state.
    name = c.hydraulics.tcs_fluid;
    fl = fluids_at(state, c);
    T_sup = state.T_sup;
    rho_sup = fl.sup.rho;
    op = dcct.pump_operating_point(inputs.s_tcs, sized.pump, c, fl);
    m_tcs = rho_sup * op.V_tcs_m3s;
    x = op.V_gpu_branch_m3s;
    y = op.V_cpu_branch_m3s;
    n_br = op.n_gpu_branches;
    % branch_thermal takes V at the first plate's density; x, y are at rho_sup (D20).
    gpu = dcct.branch_thermal(T_sup, x * (rho_sup / fl.gpu(1).rho), c.gpus_in_series, 'gpu', ...
        inputs.u, c, fl.gpu);
    cpu = dcct.branch_thermal(T_sup, y * (rho_sup / fl.cpu(1).rho), c.cpus_per_tray, 'cpu', ...
        inputs.u, c, fl.cpu);
    m_x = rho_sup * x;
    m_y = rho_sup * y;
    h_mix = (n_br * m_x * dcct.enthalpy(name, gpu.T_out_branch_C) ...
        + m_y * dcct.enthalpy(name, cpu.T_out_branch_C)) / (n_br * m_x + m_y);
    Q_tray_W = n_br * gpu.Q_branch_W + cpu.Q_branch_W;
    T_ret = dcct.enthalpy_inv(name, h_mix + c.q_other_liquid_W / m_tcs);
    cdu = dcct.cdu_hx(T_ret, inputs.T_fws_set, m_tcs, fws.m_kgs, ...
        dcct.props_mean(name, state.T_ret, state.T_cdu_out), ...
        dcct.props_mean(c.fws_fluid, inputs.T_fws_set, state.T_fws_ret), sized.cdu, c);
    Q_pump_tcs_W = op.W_pump_W * c.pump.eta_motor_vfd;  % shaft power into the fluid
    sol.state.T_sup = dcct.enthalpy_inv(name, dcct.enthalpy(name, cdu.T_tcs_out_C) ...
        + Q_pump_tcs_W / m_tcs);
    sol.state.T_ret = T_ret;
    sol.state.T_cdu_out = cdu.T_tcs_out_C;
    sol.state.T_fws_ret = cdu.T_fws_out_C;
    sol.state.gpu = gpu.T_out_C;
    sol.state.cpu = cpu.T_out_C;
    sol.T_sup_used = T_sup;
    sol.fluids = fl;
    sol.op = op;
    sol.gpu = gpu;
    sol.cpu = cpu;
    sol.cdu = cdu;
    sol.m_tcs = m_tcs;
    sol.m_x = m_x;
    sol.m_y = m_y;
    sol.h_mix = h_mix;
    sol.Q_tray_W = Q_tray_W;
    sol.Q_pump_tcs_W = Q_pump_tcs_W;
    sol.P_IT_W = c.n_trays * Q_tray_W + c.q_other_liquid_W;
end

function fside = fws_side(sol, inputs, c, sized, fws)
    % FWS pump heat (D20), dry-cooler dispatch and chiller trim (SPEC §5.6).
    water = c.fws_fluid;
    fside.Q_pump_fws_W = fws.op.W_pump_W * c.pump.eta_motor_vfd;
    fside.T_dc_in_C = dcct.enthalpy_inv(water, dcct.enthalpy(water, sol.cdu.T_fws_out_C) ...
        + fside.Q_pump_fws_W / fws.m_kgs);
    fside.dispatch = dcct.dispatch_fws(fside.T_dc_in_C, inputs.T_fws_set, inputs.T_amb, ...
        fws.m_kgs, sized.drycooler, c);
    fside.chiller = dcct.chiller(fside.dispatch.Q_trim_W, inputs.T_fws_set, inputs.T_amb, c);
end

function p = plates(sol, c)
    % Re and regime of every plate at the solved flows (C6, Re_max).
    rho_sup = sol.fluids.sup.rho;
    Re = [];
    laminar = true;
    kinds = {'gpu', 'V_gpu_branch_m3s'; 'cpu', 'V_cpu_branch_m3s'};
    for i = 1:2
        for f = sol.fluids.(kinds{i, 1})
            cp = dcct.coldplate(c.plate, f, sol.op.(kinds{i, 2}) * (rho_sup / f.rho));
            Re(end + 1) = cp.Re; %#ok<AGROW>
            laminar = laminar && strcmp(cp.regime_flag, 'laminar');
        end
    end
    p.Re_max = max(Re);
    p.all_laminar = laminar;
end

function r = energy_residuals(sol, fside, inputs, c, fws)
    % Absolute energy residuals [W] per component, TCS loop and whole plant (V5; D20).
    name = c.hydraulics.tcs_fluid;
    water = c.fws_fluid;
    h = @(T_C) dcct.enthalpy(name, T_C);
    plate_res = [];
    m_br = struct('gpu', sol.m_x, 'cpu', sol.m_y);
    for k = {'gpu', 'cpu'}
        b = sol.(k{1});
        for j = 1:numel(b.Q_W)
            plate_res(end + 1) = abs(b.Q_W(j) - m_br.(k{1}) * (h(b.T_out_C(j)) - h(b.T_in_C(j)))); %#ok<AGROW>
        end
    end
    cdu = sol.cdu;
    disp_ = fside.dispatch;
    m_tray = sol.op.n_gpu_branches * sol.m_x + sol.m_y;
    Q_in_W = sol.P_IT_W + sol.Q_pump_tcs_W;
    r.plates_W = max(plate_res);
    r.tray_mix_W = abs(sol.Q_tray_W - m_tray * (sol.h_mix - h(sol.T_sup_used)));
    r.cdu_tcs_W = abs(sol.m_tcs * (h(sol.state.T_ret) - h(cdu.T_tcs_out_C)) - cdu.Q_W);
    r.cdu_fws_W = abs(fws.m_kgs * (dcct.enthalpy(water, cdu.T_fws_out_C) ...
        - dcct.enthalpy(water, inputs.T_fws_set)) - cdu.Q_W);
    r.loop_W = abs(Q_in_W - cdu.Q_W);
    r.plant_W = abs(Q_in_W + fside.Q_pump_fws_W - disp_.Q_dc_W - disp_.Q_trim_W);
end

function out = outputs(sol, inputs, c, sized, fws, iterations, history)
    % Outputs, totals (SPEC §5.7), constraint flags (§5.8) and diagnostics (§6).
    LPM_PER_M3S = 60000;
    PA_PER_KPA = 1000;
    fside = fws_side(sol, inputs, c, sized, fws);
    pl = plates(sol, c);
    disp_ = fside.dispatch;
    op = sol.op;
    P_cool_W = op.W_pump_W + fws.op.W_pump_W + disp_.W_fan_W + fside.chiller.W_chiller_W;
    rho_ret = dcct.props(c.hydraulics.tcs_fluid, sol.state.T_ret).rho;
    out.T_j_max = max(sol.gpu.T_j_C);
    out.T_tcs_sup = sol.T_sup_used;
    out.T_tcs_ret = sol.state.T_ret;
    out.T_fws_sup = inputs.T_fws_set;
    out.T_fws_ret = sol.cdu.T_fws_out_C;
    out.V_tcs_lpm = op.V_tcs_m3s * LPM_PER_M3S;
    out.V_fws_lpm = fws.V_m3s * LPM_PER_M3S;
    out.s_tcs = inputs.s_tcs;
    out.s_fws = fws.op.s_fws;
    out.s_fan = disp_.s_fan;
    out.mode = disp_.mode;
    out.dp_tcs_kPa = op.dp_total_Pa / PA_PER_KPA;
    out.P_IT_W = sol.P_IT_W;
    out.W_pump_tcs_W = op.W_pump_W;
    out.W_pump_fws_W = fws.op.W_pump_W;
    out.W_fan_W = disp_.W_fan_W;
    out.W_chiller_W = fside.chiller.W_chiller_W;
    out.P_cool_W = P_cool_W;
    out.P_total_W = sol.P_IT_W + P_cool_W;
    out.pPUE_cool = (sol.P_IT_W + P_cool_W) / sol.P_IT_W;
    out = heat_fields(out, sol, fside);
    out.Re_max = pl.Re_max;
    out.all_laminar = pl.all_laminar;
    out.kappa_max = max(sol.gpu.kappa);
    out.T_j_C = sol.gpu.T_j_C;
    out.v_manifold_ret_ms = sol.m_tcs / (rho_ret * pi * c.constraints.manifold_ID_m^2 / 4);
    out.converged = true;
    out.iterations = iterations;
    out.residual_history_K = history;
    out.op_iterations = op.iterations;
    out.split_iterations = op.split_iterations;
    out = add_flags(out, inputs, c);
    out.energy_residuals_W = energy_residuals(sol, fside, inputs, c, fws);
end

function out = heat_fields(out, sol, fside)
    % Heat flows and CDU/FWS diagnostics.
    disp_ = fside.dispatch;
    out.Q_cdu_W = sol.cdu.Q_W;
    out.Q_dc_W = disp_.Q_dc_W;
    out.Q_trim_W = disp_.Q_trim_W;
    out.Q_pump_tcs_W = sol.Q_pump_tcs_W;
    out.Q_pump_fws_W = fside.Q_pump_fws_W;
    out.T_cdu_out_C = sol.cdu.T_tcs_out_C;
    out.T_dc_in_C = fside.T_dc_in_C;
    out.T_coil_out_C = disp_.T_coil_out_C;
    out.bypass_frac = disp_.bypass_frac;
    out.coil_freeze_risk = disp_.coil_freeze_risk;
    out.COP = fside.chiller.COP;
    out.lift_clipped = fside.chiller.lift_clipped;
    out.eps_cdu = sol.cdu.eps;
    out.UA_cdu_WK = sol.cdu.UA_WK;
end

function out = add_flags(out, inputs, c)
    % Constraint flags C1-C7, T_dew_C and feasible (SPEC §5.8).
    st = out;
    st.RH_room = inputs.RH_room;
    st.T_fws_set = inputs.T_fws_set;
    st.w_class = w_class_of(inputs, c);
    flags = dcct.constraints(st, c);
    names = fieldnames(flags);
    for i = 1:numel(names)
        out.(names{i}) = flags.(names{i});
    end
    out.feasible = ~any([flags.C1, flags.C2, flags.C3, flags.C4, flags.C5, flags.C6, flags.C7]);
end
