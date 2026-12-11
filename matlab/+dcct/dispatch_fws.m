function out = dispatch_fws(T_dc_in_C, T_set_C, T_amb_C, m_fws_kgs, sized, cfg)
%DISPATCH_FWS Dry-cooler fan speed, bypass and chiller trim that deliver T_fws_set (SPEC §5.6; D20).
%   out = dcct.dispatch_fws(T_dc_in_C, T_set_C, T_amb_C, m_fws_kgs, sized, cfg)
%
%   Load Q_need = m (h(T_in) - h(T_set)). Modes:
%     'chiller'  T_amb >= T_in: dry cooler bypassed, fans off, the chiller takes Q_need.
%     'partial'  s_fan = 1 cannot reach T_set: the outlet solves m (h(T_in) - h(T_out)) =
%                Q_dc(1, secant cp over [T_out, T_in]) on [T_set, T_in]; chiller trims the rest.
%                D22: if fans off with the chiller taking Q_need needs less W_fan + W_chiller,
%                'chiller' mode is used instead (ties stay 'partial'). s_fan is not optimised
%                otherwise (the Carnot-fraction COP is optimistic at low lift).
%     'free'     minimum s_fan in constraints.s_fan_range with Q_dc(s) = Q_need. If even the
%                minimum speed overcools, s_fan = minimum and a bypass sends the share b of the
%                flow through the coil with Q_dc(b) = Q_need; mixing restores T_set. The coil
%                outlet T_coil = T_in - Q_need/(b m cp_secant[T_set, T_in]) is a diagnostic;
%                coil_freeze_risk flags T_coil <= 0 degC (flag, not error).
%
%   Inputs: T_dc_in_C (CDU outlet + FWS pump heat) [degC] > T_set_C; T_set_C, T_amb_C [degC];
%     m_fws_kgs [kg/s] > 0; sized  dcct.size_drycooler output; cfg  full config.
%   Output struct fields: mode [char]; s_fan [-] (0 in chiller mode); W_fan_W, Q_dc_W, Q_trim_W
%     [W]; T_dc_out_C [degC] (after bypass mixing); T_coil_out_C [degC] (NaN when bypassed);
%     bypass_frac [-]; coil_freeze_risk [logical]; iterations [-].
%   Errors: dcct:dispatch_fws:badInput; dcct:dispatch_fws:noConvergence.
%   Python twin: dcct.physics.drycooler.dispatch_fws.
    if ~(T_dc_in_C > T_set_C && m_fws_kgs > 0)
        error('dcct:dispatch_fws:badInput', ...
            'dispatch_fws: need T_dc_in_C > T_set_C and m_fws_kgs > 0, got %g, %g, %g', ...
            T_dc_in_C, T_set_C, m_fws_kgs);
    end
    fluid = cfg.fws_fluid;
    Q_need = m_fws_kgs * (dcct.enthalpy(fluid, T_dc_in_C) - dcct.enthalpy(fluid, T_set_C));
    chiller_only = make_out('chiller', 0, 0, 0, Q_need, T_dc_in_C, NaN, 0, 0);
    if T_amb_C >= T_dc_in_C
        out = chiller_only;
        return
    end
    s_lo = cfg.constraints.s_fan_range(1);
    s_hi = cfg.constraints.s_fan_range(2);
    C_w = m_fws_kgs * dcct.cp_mean(fluid, T_set_C, T_dc_in_C);
    Q_dc = @(s) dcct.drycooler(s, T_dc_in_C, T_amb_C, C_w, sized, cfg).Q_W;
    if Q_dc(s_hi) < Q_need
        out = partial(T_dc_in_C, T_set_C, T_amb_C, m_fws_kgs, Q_need, sized, cfg);
        % D22: the trim and full-load chillers share T_set and T_amb, so the same COP.
        W_part = out.W_fan_W + dcct.chiller(out.Q_trim_W, T_set_C, T_amb_C, cfg).W_chiller_W;
        W_off = dcct.chiller(Q_need, T_set_C, T_amb_C, cfg).W_chiller_W;
        if W_off < W_part
            out = chiller_only;
        end
        return
    end
    if Q_dc(s_lo) >= Q_need
        out = bypass(T_dc_in_C, T_set_C, T_amb_C, C_w, Q_need, s_lo, sized, cfg);
        return
    end
    dc = cfg.drycooler;
    [s_fan, iterations] = brent_root(@(s) Q_dc(s) - Q_need, s_lo, s_hi, dc.tol_dimless, ...
        dc.max_iter, 'dispatch_fws');
    W_fan = dcct.drycooler(s_fan, T_dc_in_C, T_amb_C, C_w, sized, cfg).W_fan_W;
    out = make_out('free', s_fan, W_fan, Q_need, 0, T_set_C, T_set_C, 1, iterations);
end

function out = partial(T_in_C, T_set_C, T_amb_C, m_kgs, Q_need, sized, cfg)
    % Full fan; outlet T with m dh = Q_dc(1, secant cp over [T, T_in]) on [T_set, T_in].
    fluid = cfg.fws_fluid;
    dc = cfg.drycooler;
    h_in = dcct.enthalpy(fluid, T_in_C);
    s_hi = cfg.constraints.s_fan_range(2);
    g = @(T_C) m_kgs * (h_in - dcct.enthalpy(fluid, T_C)) - dcct.drycooler(s_hi, T_in_C, ...
        T_amb_C, m_kgs * dcct.cp_mean(fluid, T_C, T_in_C), sized, cfg).Q_W;
    [T_out_C, iterations] = brent_root(g, T_set_C, T_in_C, dc.tol_K, dc.max_iter, 'dispatch_fws');
    Q_dc = m_kgs * (h_in - dcct.enthalpy(fluid, T_out_C));
    W_fan = sized.W_fan_rated_W * s_hi^dc.fan_power_exponent;
    out = make_out('partial', s_hi, W_fan, Q_dc, Q_need - Q_dc, T_out_C, T_out_C, 1, iterations);
end

function out = bypass(T_in_C, T_set_C, T_amb_C, C_w, Q_need, s_lo, sized, cfg)
    % Minimum fan overcools: coil flow share b with Q_dc(b) = Q_need, mixed back to T_set.
    dc = cfg.drycooler;
    [b, iterations] = brent_root(@(b) coil_excess(b, s_lo, T_in_C, T_amb_C, C_w, Q_need, ...
        sized, cfg), 0, 1, dc.tol_dimless, dc.max_iter, 'dispatch_fws');
    T_coil_C = T_in_C - Q_need / (b * C_w);
    W_fan = sized.W_fan_rated_W * s_lo^dc.fan_power_exponent;
    out = make_out('free', s_lo, W_fan, Q_need, 0, T_set_C, T_coil_C, b, iterations);
end

function r = coil_excess(b, s_lo, T_in_C, T_amb_C, C_w, Q_need, sized, cfg)
    if b == 0
        r = -Q_need;
    else
        r = dcct.drycooler(s_lo, T_in_C, T_amb_C, b * C_w, sized, cfg).Q_W - Q_need;
    end
end

function out = make_out(mode, s_fan, W_fan_W, Q_dc_W, Q_trim_W, T_dc_out_C, T_coil_out_C, ...
        bypass_frac, iterations)
    out.mode = mode;
    out.s_fan = s_fan;
    out.W_fan_W = W_fan_W;
    out.Q_dc_W = Q_dc_W;
    out.Q_trim_W = Q_trim_W;
    out.T_dc_out_C = T_dc_out_C;
    out.T_coil_out_C = T_coil_out_C;
    out.bypass_frac = bypass_frac;
    out.coil_freeze_risk = T_coil_out_C <= 0;
    out.iterations = iterations;
end
