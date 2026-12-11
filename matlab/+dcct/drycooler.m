function out = drycooler(s_fan, T_w_in_C, T_air_C, C_w_WK, sized, cfg)
%DRYCOOLER Coil duty at fan speed s_fan (SPEC §5.6).
%   out = dcct.drycooler(s_fan, T_w_in_C, T_air_C, C_w_WK, sized, cfg)
%
%   UA = UA_rated s^UA_fan_exponent, C_air = C_air,rated s, W_fan = W_fan,rated s^fan_power_exponent;
%   Q = eps C_min (T_w,in - T_air).
%
%   Inputs: s_fan [-] > 0; T_w_in_C, T_air_C [degC]; C_w_WK water capacity rate [W/K] > 0;
%     sized  dcct.size_drycooler output; cfg  full config (drycooler).
%   Output struct fields: Q_W [W]; eps, NTU, C_r [-]; UA_WK, C_air_WK [W/K]; W_fan_W [W].
%   Errors: dcct:drycooler:badInput.
%   Python twin: dcct.physics.drycooler.drycooler.
    if ~(s_fan > 0 && C_w_WK > 0)
        error('dcct:drycooler:badInput', ...
            'drycooler: need s_fan > 0 and C_w_WK > 0, got %g, %g', s_fan, C_w_WK);
    end
    dc = cfg.drycooler;
    UA_WK = sized.UA_rated_WK * s_fan^dc.UA_fan_exponent;
    C_air = sized.C_air_rated_WK * s_fan;
    C_min = min(C_w_WK, C_air);
    C_r = min(C_w_WK, C_air) / max(C_w_WK, C_air);
    e = dcct.eps_crossflow_unmixed(UA_WK / C_min, C_r);
    out.Q_W = e * C_min * (T_w_in_C - T_air_C);
    out.eps = e;
    out.NTU = UA_WK / C_min;
    out.C_r = C_r;
    out.UA_WK = UA_WK;
    out.C_air_WK = C_air;
    out.W_fan_W = sized.W_fan_rated_W * s_fan^dc.fan_power_exponent;
end
