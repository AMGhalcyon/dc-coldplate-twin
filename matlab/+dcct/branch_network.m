function out = branch_network(V_tray_m3s, cfg, fluids)
%BRANCH_NETWORK Flow split inside one tray: all branches share one dp (SPEC §4, §5.4; D15).
%   out = dcct.branch_network(V_tray_m3s, cfg, fluids)
%
%   GPU branches: gpus_per_tray/gpus_in_series identical branches of gpus_in_series plates in
%   series. CPU branch: one branch of cpus_per_tray plates in series. Because the GPU branches
%   are identical, the split is one bracketed root on the per-GPU-branch flow x:
%   dp_gpu(x) - dp_cpu(V_tray - n_gpu_br*x) = 0 on [0, V_tray/n_gpu_br]. dp_gpu rises and dp_cpu
%   falls with x, so the endpoints have opposite signs and the root is unique.
%
%   Inputs:
%     V_tray_m3s  tray flow [m^3/s], >= 0
%     cfg         full config (gpus_per_tray, gpus_in_series, cpus_per_tray, plate,
%                 hydraulics: tol_m3s [m^3/s] absolute, max_iter [-])
%     fluids      sup: dcct.props struct at the tray inlet (= TCS supply); gpu, cpu: struct
%                 arrays of dcct.props outputs, one per series position. Branch flows are
%                 volume flows at the tray-inlet density rho_sup, so n_br*x + y = V_tray
%                 conserves mass; plate k sees V*rho_sup/rho_k (D15 open item, owner's rho_in
%                 form; D20).
%
%   Output struct fields:
%     V_gpu_branch_m3s, V_cpu_branch_m3s [m^3/s]; n_gpu_branches [-]; dp_branch_Pa [Pa]
%     (GPU-branch side); residual_Pa [Pa]; iterations [-]
%
%   Errors: dcct:branch_network:badInput (negative flow, no GPU or CPU plate, gpus_per_tray
%   not divisible by gpus_in_series, or fewer fluids than series positions);
%   dcct:branch_network:noConvergence; from dcct.coldplate (e.g. dcct:coldplate:turbulent).
%   Python twin: dcct.physics.hydraulics.branch_network (scipy brentq).
    n_ser = cfg.gpus_in_series;
    n_cpu = cfg.cpus_per_tray;
    n_gpu = cfg.gpus_per_tray;
    if ~(V_tray_m3s >= 0 && n_ser >= 1 && n_cpu >= 1 && n_gpu >= 1 ...
            && mod(n_gpu, n_ser) == 0 && numel(fluids.gpu) >= n_ser ...
            && numel(fluids.cpu) >= n_cpu)
        error('dcct:branch_network:badInput', ...
            ['branch_network: need V_tray_m3s >= 0, gpus_per_tray >= 1 divisible by ' ...
             'gpus_in_series, cpus_per_tray >= 1 and one fluid per series position; ' ...
             'got %g, %g, %g, %g, %g gpu / %g cpu fluids'], ...
            V_tray_m3s, n_gpu, n_ser, n_cpu, numel(fluids.gpu), numel(fluids.cpu));
    end
    n_br = n_gpu / n_ser;
    hyd = cfg.hydraulics;
    rho_sup = fluids.sup.rho;
    dp_gpu = @(x) dp_series(cfg.plate, fluids.gpu, x, n_ser, hyd, rho_sup);
    % max: rounding at the x = V_tray/n_br endpoint
    g = @(x) dp_gpu(x) - dp_series(cfg.plate, fluids.cpu, max(V_tray_m3s - n_br * x, 0), ...
        n_cpu, hyd, rho_sup);

    if V_tray_m3s == 0
        out = split(0, 0, n_br, 0, 0, 0);
        return
    end
    x_hi = V_tray_m3s / n_br;
    % fzero's error is <= 4*TolX*max(|x|,1); scale TolX so it is <= tol_m3s (as leakage.m, D14).
    TolX = max(hyd.tol_m3s / (4 * max(x_hi, 1)), eps);
    g(0);  % evaluate the endpoints first: fzero would wrap their errors and drop the identifier
    g(x_hi);
    [x, ~, exitflag, info] = fzero(g, [0, x_hi], optimset('TolX', TolX));
    if exitflag ~= 1 || info.iterations > hyd.max_iter
        error('dcct:branch_network:noConvergence', ...
            'branch_network: fzero did not converge (exitflag %d, %d iterations)', ...
            exitflag, info.iterations);
    end
    out = split(x, V_tray_m3s - n_br * x, n_br, dp_gpu(x), abs(g(x)), info.iterations);
end

function dp_Pa = dp_series(plate, fluid_list, V_m3s, n, hyd, rho_sup)
    % V is measured at rho_sup, so plate k sees V_k = V*(rho_sup/rho_k) (D15, D20). Ratio first:
    % rho/rho is exactly 1, so equal properties give V_k == V bit for bit.
    dp_Pa = 0;
    for k = 1:n
        V_k_m3s = V_m3s * (rho_sup / fluid_list(k).rho);
        dp_Pa = dp_Pa + dcct.plate_dp(plate, fluid_list(k), V_k_m3s, hyd);
    end
end

function out = split(x, y, n_br, dp_Pa, residual_Pa, iterations)
    out.V_gpu_branch_m3s = x;
    out.V_cpu_branch_m3s = y;
    out.n_gpu_branches = n_br;
    out.dp_branch_Pa = dp_Pa;
    out.residual_Pa = residual_Pa;
    out.iterations = iterations;
end
