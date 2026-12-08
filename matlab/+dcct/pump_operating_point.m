function out = pump_operating_point(s, pump_params, cfg, fluids)
%PUMP_OPERATING_POINT TCS operating point: dp_pump(V, s) = dp_sys(V), bracketed (SPEC §5.4, §6).
%   out = dcct.pump_operating_point(s, pump_params, cfg, fluids)
%
%   The bracket's upper end is the plate-free operating point (pump curve against the fixed
%   components only, itself a bracketed root on [0, run-out flow]). Plates only add dp, so the
%   true root lies below it; this keeps trial flows near the operating flow, so no trial point
%   trips the plate turbulence guard (decisions.md D15).
%
%   Inputs:
%     s            TCS pump speed fraction s_tcs [-], > 0
%     pump_params  dcct.size_pump output
%     cfg          full config (pump, hydraulics: tol_m3s [m^3/s], max_iter)
%     fluids       dcct.system_dp fluids
%
%   Output: dcct.system_dp fields at the root, plus dcct.pump fields, V_tcs_m3s [m^3/s],
%     V_upper_m3s [m^3/s] (bracket end), residual_Pa [Pa], iterations [-].
%   Errors: dcct:pump_operating_point:badInput (s <= 0 or not finite);
%   dcct:pump_operating_point:noConvergence; from dcct.system_dp (e.g. dcct:coldplate:turbulent).
%   Python twin: dcct.physics.pump.pump_operating_point (scipy brentq).
    if ~(s > 0 && isfinite(s))
        error('dcct:pump_operating_point:badInput', ...
            'pump_operating_point: s must be > 0 and finite, got %g', s);
    end
    hyd = cfg.hydraulics;
    dp_pump = @(V) dcct.pump(V, s, pump_params, cfg.pump).dp_pump_Pa;
    V_runout_m3s = s * sqrt(pump_params.a0_Pa / pump_params.a2_Pas2m6);
    V_upper_m3s = brent( ...
        @(V) dp_pump(V) - dcct.rack_components_dp(V, cfg, fluids).dp_components_Pa, ...
        V_runout_m3s, hyd);
    f = @(V) dp_pump(V) - dcct.system_dp(V, cfg, fluids).dp_total_Pa;
    [V_m3s, iterations] = brent(f, V_upper_m3s, hyd);

    out = dcct.system_dp(V_m3s, cfg, fluids);
    p = dcct.pump(V_m3s, s, pump_params, cfg.pump);
    names = fieldnames(p);
    for i = 1:numel(names)
        out.(names{i}) = p.(names{i});
    end
    out.V_tcs_m3s = V_m3s;
    out.V_upper_m3s = V_upper_m3s;
    out.residual_Pa = abs(f(V_m3s));
    out.iterations = iterations;
end

function [V_m3s, iterations] = brent(f, V_hi_m3s, hyd)
    % fzero's error is <= 4*TolX*max(|V|,1); scale TolX so it is <= tol_m3s (as leakage.m, D14).
    TolX = max(hyd.tol_m3s / (4 * max(V_hi_m3s, 1)), eps);
    f(0);  % evaluate the endpoints first: fzero would wrap their errors and drop the identifier
    f(V_hi_m3s);
    [V_m3s, ~, exitflag, info] = fzero(f, [0, V_hi_m3s], optimset('TolX', TolX));
    iterations = info.iterations;
    if exitflag ~= 1 || iterations > hyd.max_iter
        error('dcct:pump_operating_point:noConvergence', ...
            ['pump_operating_point: fzero did not converge on [0, %.6g] m3/s ' ...
             '(exitflag %d, %d iterations)'], V_hi_m3s, exitflag, iterations);
    end
end
