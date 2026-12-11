function T_dew_C = dew_point(T_C, RH, cfg)
%DEW_POINT Dew point by the Magnus formula (SPEC §5.8 C2).
%   T_dew_C = dcct.dew_point(T_C, RH, cfg)
%
%   gamma = ln(RH) + a T/(b + T), T_dew = b gamma/(a - gamma), a = constraints.magnus_a,
%   b = constraints.magnus_b_C.
%
%   Inputs: T_C air temperature [degC]; RH [-] in (0, 1]; cfg  full config (constraints).
%   Output: T_dew_C [degC].
%   Errors: dcct:dew_point:badInput.
%   Python twin: dcct.physics.constraints.dew_point.
    if ~(RH > 0 && RH <= 1)
        error('dcct:dew_point:badInput', 'dew_point: RH must be in (0, 1], got %g', RH);
    end
    a = cfg.constraints.magnus_a;
    b = cfg.constraints.magnus_b_C;
    gamma = log(RH) + a * T_C / (b + T_C);
    T_dew_C = b * gamma / (a - gamma);
end
