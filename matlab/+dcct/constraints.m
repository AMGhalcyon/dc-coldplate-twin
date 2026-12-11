function out = constraints(state, cfg)
%CONSTRAINTS Feasibility flags C1-C7 (SPEC §5.8; true = violated).
%   out = dcct.constraints(state, cfg)
%
%   C1 T_j_max > T_j_lim - T_j_margin_K; C2 T_tcs_sup < T_dew(room) + dew_margin_K; C3 T_fws_set >
%   the W-class limit; C4 T_tcs_ret > T_tcs_ret_max_C; C5 return-manifold velocity >
%   v_manifold_max_ms (worst case, D15); C6 any plate not laminar; C7 s_tcs or s_fws outside
%   their ranges, or fans running outside s_fan_range (s_fan = 0, fans off, is not a violation).
%
%   Inputs:
%     state  struct: T_j_max, T_tcs_sup, T_tcs_ret, T_fws_set [degC]; RH_room [-];
%            v_manifold_ret_ms [m/s]; all_laminar [logical]; s_tcs, s_fws, s_fan [-];
%            w_class (char, a field of constraints.w_class_limits_C)
%     cfg    full config (constraints, T_j_lim_C, room.T_room_C)
%   Output struct fields: C1 ... C7 [logical]; T_dew_C [degC].
%   Errors: dcct:constraints:badWClass; dcct:dew_point:badInput.
%   Python twin: dcct.physics.constraints.constraints.
    c = cfg.constraints;
    limits = c.w_class_limits_C;
    if ~isfield(limits, state.w_class)
        error('dcct:constraints:badWClass', 'constraints: w_class must be one of %s, got ''%s''', ...
            strjoin(sort(fieldnames(limits))', ', '), state.w_class);
    end
    T_dew_C = dcct.dew_point(cfg.room.T_room_C, state.RH_room, cfg);
    outside = @(x, bounds) ~(bounds(1) <= x && x <= bounds(2));
    out.C1 = state.T_j_max > cfg.T_j_lim_C - c.T_j_margin_K;
    out.C2 = state.T_tcs_sup < T_dew_C + c.dew_margin_K;
    out.C3 = state.T_fws_set > limits.(state.w_class);
    out.C4 = state.T_tcs_ret > c.T_tcs_ret_max_C;
    out.C5 = state.v_manifold_ret_ms > c.v_manifold_max_ms;
    out.C6 = ~state.all_laminar;
    out.C7 = outside(state.s_tcs, c.s_tcs_range) || outside(state.s_fws, c.s_fws_range) ...
        || (state.s_fan > 0 && outside(state.s_fan, c.s_fan_range));
    out.T_dew_C = T_dew_C;
end
