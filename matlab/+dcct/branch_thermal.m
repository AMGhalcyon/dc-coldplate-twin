function out = branch_thermal(T_in_C, V_branch_m3s, n_series, kind, u, cfg, fluids_branch)
%BRANCH_THERMAL Plate-by-plate temperatures along a branch: T_in,k+1 = T_in,k + Q_k/(m_dot c_p) (E9).
%   out = dcct.branch_thermal(T_in_C, V_branch_m3s, n_series, kind, u, cfg, fluids_branch)
%
%   GPU plates: dcct.plate_thermal (E1-E9) then dcct.leakage (§5.3) at the plate's own inlet, so a
%   downstream GPU sees pre-heated coolant. CPU plates: Q = u*P_cpu, caloric rise only (no CPU
%   junction model; decisions.md D15).
%
%   Inputs:
%     T_in_C         branch inlet temperature [degC], finite
%     V_branch_m3s   branch volume flow at the first plate's density [m^3/s], > 0. The mass
%                    flow m_dot = rho_1*V is the same at every plate, so plate k sees
%                    V*rho_1/rho_k (D15).
%     n_series       plates in series [-], >= 1
%     kind           'gpu' or 'cpu'
%     u              utilisation [-], finite, >= 0
%     cfg            full config (plate, gpu_tdp_W, cpu_power_W, leakage)
%     fluids_branch  struct array of dcct.props outputs, one per series position (>= n_series)
%
%   Output struct fields: per-plate row vectors T_in_C, T_out_C [degC], Q_W [W], T_j_C [degC],
%     kappa [-] (NaN for CPU plates); T_out_branch_C [degC], Q_branch_W [W].
%   Errors: dcct:branch_thermal:badInput; from dcct.coldplate / dcct.leakage (incl.
%   dcct:leakage:thermalRunaway).
%   Python twin: dcct.physics.branch_thermal.branch_thermal.
    if ~(any(strcmp(kind, {'gpu', 'cpu'})) && n_series >= 1 ...
            && numel(fluids_branch) >= n_series && isfinite(T_in_C) && isfinite(u) && u >= 0)
        error('dcct:branch_thermal:badInput', ...
            ['branch_thermal: need kind ''gpu'' or ''cpu'', n_series >= 1, one fluid per ' ...
             'plate, finite T_in_C and finite u >= 0; got ''%s'', %g, %g, %g, %g'], ...
            kind, n_series, numel(fluids_branch), T_in_C, u);
    end
    [T_in, T_out, Q, T_j, kappa] = deal(zeros(1, n_series));
    T_C = T_in_C;
    for k = 1:n_series
        fluid = fluids_branch(k);
        % One mass flow through the series (D15). Ratio first: equal rho gives V_m3s == V exactly.
        V_m3s = V_branch_m3s * (fluids_branch(1).rho / fluid.rho);
        if strcmp(kind, 'gpu')
            pt = dcct.plate_thermal(cfg.plate, fluid, V_m3s);
            lk = dcct.leakage(T_C, pt.R_total_KW, u, cfg.gpu_tdp_W, cfg.leakage);
            Q(k) = lk.P_gpu_W;
            R_cal_KW = pt.R_cal_KW;
            T_j(k) = lk.T_j_C;
            kappa(k) = lk.kappa;
        else
            Q(k) = u * cfg.cpu_power_W;
            R_cal_KW = dcct.coldplate(cfg.plate, fluid, V_m3s).R_cal_KW;
            T_j(k) = NaN;
            kappa(k) = NaN;
        end
        T_in(k) = T_C;
        T_out(k) = T_C + Q(k) * R_cal_KW;
        T_C = T_out(k);
    end
    out.T_in_C = T_in;
    out.T_out_C = T_out;
    out.Q_W = Q;
    out.T_j_C = T_j;
    out.kappa = kappa;
    out.T_out_branch_C = T_C;
    out.Q_branch_W = sum(Q);
end
