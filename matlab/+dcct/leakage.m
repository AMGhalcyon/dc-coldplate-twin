function out = leakage(T_in_C, R_total_KW, u, gpu_tdp_W, leak)
%LEAKAGE GPU leakage-power coupling (SPEC §5.3), solved on E9 (decisions.md D14).
%   out = dcct.leakage(T_in_C, R_total_KW, u, gpu_tdp_W, leak)
%
%   Root of h(T) = T - T_in - R_total*(P_dyn + P_leak(T)), with
%   P_leak = f_leak*TDP*exp(beta*(T - T_ref)), P_dyn = u*(1 - f_leak)*TDP.
%   h is concave with its maximum at T* = T_ref + log(1/(beta*R_total*f_leak*TDP))/beta,
%   where kappa = beta*P_leak*R_total = 1. A steady state exists iff
%   T_in < T_in_runaway = T* - R_total*P_dyn - 1/beta (closed form, checked first). The stable
%   root is then bracketed by [T_in, T*] and found by fzero (Brent) to an absolute tol_K.
%   Without feedback (beta*f_leak = 0): T_j = T_in + R_total*(P_dyn + f_leak*TDP).
%
%   Inputs:
%     T_in_C      plate coolant inlet temperature [degC]
%     R_total_KW  junction-to-inlet resistance from dcct.plate_thermal [K/W], > 0
%     u           GPU utilisation [-], >= 0
%     gpu_tdp_W   GPU thermal design power [W], > 0
%     leak        cfg.leakage: f_leak [-] in [0, 1), beta_perK [1/K] >= 0, T_ref_C [degC],
%                 tol_K (absolute root tolerance) [K], max_iter [-]
%
%   Output struct fields:
%     T_j_C [degC]; P_gpu_W, P_dyn_W, P_leak_W [W]; kappa [-] (at the root, < 1);
%     feedback_gain = 1/(1 - kappa) = dT_j/dT_in [-]; iterations [-] (fzero; 0 without
%     feedback); residual_K = |h(T_j)| [K]; T_in_runaway_C [degC] (Inf without feedback)
%
%   Errors: dcct:leakage:badInput (incl. non-finite T_in); dcct:leakage:thermalRunaway
%   (T_in >= T_in_runaway, no steady state, or kappa >= 1 at the root because T_in is within
%   rounding of the threshold; solve_rack_batch must flag it, not crash); dcct:leakage:noConvergence
%   (fzero failed or exceeded max_iter; cannot happen with a valid bracket).
%   Python twin: dcct.physics.leakage.leakage (scipy brentq).
    f = leak.f_leak;
    beta = leak.beta_perK;
    T_ref_C = leak.T_ref_C;
    if ~(isfinite(T_in_C) && R_total_KW > 0 && gpu_tdp_W > 0 && u >= 0 && f >= 0 && f < 1 ...
            && beta >= 0)
        error('dcct:leakage:badInput', ...
            ['leakage: need finite T_in_C, R_total_KW > 0, gpu_tdp_W > 0, u >= 0, ' ...
             '0 <= f_leak < 1, beta_perK >= 0; got %g, %g, %g, %g, %g, %g'], ...
            T_in_C, R_total_KW, gpu_tdp_W, u, f, beta);
    end
    P_dyn_W = u * (1 - f) * gpu_tdp_W;
    P_leak_ref_W = f * gpu_tdp_W;
    kappa_ref = beta * R_total_KW * P_leak_ref_W;  % kappa at T_j = T_ref

    if kappa_ref == 0  % f_leak = 0 or beta = 0: leakage (if any) is temperature-independent
        T_j_C = T_in_C + R_total_KW * (P_dyn_W + P_leak_ref_W);
        out = result(T_j_C, P_dyn_W, P_leak_ref_W, 0, 0, 0, Inf);
        return
    end

    T_star_C = T_ref_C - log(kappa_ref) / beta;  % not log(1/k): 1/k overflows for denormal k
    T_in_runaway_C = T_star_C - R_total_KW * P_dyn_W - 1 / beta;
    if T_in_C >= T_in_runaway_C
        error('dcct:leakage:thermalRunaway', ...
            ['leakage: no steady state: thermal runaway (a real GPU would throttle); ' ...
             'T_in = %.3f C >= T_in_runaway = %.3f C'], T_in_C, T_in_runaway_C);
    end

    h = @(T_C) T_C - T_in_C - R_total_KW * (P_dyn_W + P_leak_ref_W * exp(beta * (T_C - T_ref_C)));
    % fzero stops when the half-bracket <= 2*TolX*max(|T|,1), so the root error is at most
    % 4*TolX*max(|T|,1); scale TolX so that this is <= tol_K (absolute, like brentq's xtol).
    % Floor at eps so fzero can always terminate when T* >> T_j (beta -> 0); the root error is
    % then about 4*eps*|T*|, still far below tol_K for any realistic beta.
    TolX = max(leak.tol_K / (4 * max([abs(T_in_C), abs(T_star_C), 1])), eps);
    [T_j_C, ~, exitflag, info] = fzero(h, [T_in_C, T_star_C], optimset('TolX', TolX));
    if exitflag ~= 1 || info.iterations > leak.max_iter
        error('dcct:leakage:noConvergence', ...
            'leakage: fzero did not converge on [%.3f, %.3f] C (exitflag %d, %d iterations)', ...
            T_in_C, T_star_C, exitflag, info.iterations);
    end
    P_leak_W = P_leak_ref_W * exp(beta * (T_j_C - T_ref_C));
    kappa = beta * P_leak_W * R_total_KW;
    if kappa >= 1  % T_in within rounding of T_in_runaway: the double-root boundary (D14)
        error('dcct:leakage:thermalRunaway', ...
            ['leakage: no steady state: thermal runaway (a real GPU would throttle); ' ...
             'kappa = %.17g >= 1 at T_in = %.17g C, within rounding of T_in_runaway = %.17g C'], ...
            kappa, T_in_C, T_in_runaway_C);
    end
    out = result(T_j_C, P_dyn_W, P_leak_W, kappa, info.iterations, abs(h(T_j_C)), T_in_runaway_C);
end

function out = result(T_j_C, P_dyn_W, P_leak_W, kappa, iterations, residual_K, T_in_runaway_C)
    out.T_j_C = T_j_C;
    out.P_gpu_W = P_dyn_W + P_leak_W;
    out.P_dyn_W = P_dyn_W;
    out.P_leak_W = P_leak_W;
    out.kappa = kappa;
    out.feedback_gain = 1 / (1 - kappa);
    out.iterations = iterations;
    out.residual_K = residual_K;
    out.T_in_runaway_C = T_in_runaway_C;
end
