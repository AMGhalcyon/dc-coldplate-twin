function out = chiller(Q_trim_W, T_set_C, T_amb_C, cfg)
%CHILLER Chiller electrical power for a trim duty, Carnot-fraction model (SPEC §5.6).
%   out = dcct.chiller(Q_trim_W, T_set_C, T_amb_C, cfg)
%
%   COP = eta_II T_evap/(T_cond - T_evap) [K], T_evap = T_fws_set - dT_e, T_cond = T_amb + dT_c;
%   W = Q_trim/COP. A lift below chiller.min_lift_K is clipped to it and flagged when the chiller
%   runs (Q_trim > 0).
%
%   Inputs: Q_trim_W [W] >= 0; T_set_C, T_amb_C [degC]; cfg  full config (chiller).
%   Output struct fields: COP [-]; W_chiller_W [W]; lift_K [K] (after the clip); lift_clipped.
%   Errors: dcct:chiller:badInput.
%   Python twin: dcct.physics.chiller.chiller.
    KELVIN_OFFSET = 273.15;
    if ~(Q_trim_W >= 0)
        error('dcct:chiller:badInput', 'chiller: Q_trim_W must be >= 0, got %g', Q_trim_W);
    end
    ch = cfg.chiller;
    T_evap_K = T_set_C - ch.dT_evap_K + KELVIN_OFFSET;
    T_cond_K = T_amb_C + ch.dT_cond_K + KELVIN_OFFSET;
    lift_K = max(T_cond_K - T_evap_K, ch.min_lift_K);
    COP = ch.eta_II * T_evap_K / lift_K;
    out.COP = COP;
    out.W_chiller_W = Q_trim_W / COP;
    out.lift_K = lift_K;
    out.lift_clipped = Q_trim_W > 0 && T_cond_K - T_evap_K < ch.min_lift_K;
end
