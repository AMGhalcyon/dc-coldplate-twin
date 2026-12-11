function e = eps_crossflow_unmixed(NTU, C_r)
%EPS_CROSSFLOW_UNMIXED Cross-flow effectiveness, both fluids unmixed (Incropera; SPEC §5.6).
%   e = dcct.eps_crossflow_unmixed(NTU, C_r)
%
%   eps = 1 - exp[(NTU^0.22/C_r)(exp(-C_r NTU^0.78) - 1)], with expm1 so C_r -> 0 is accurate;
%   C_r = 0 gives the limit 1 - exp(-NTU).
%
%   Inputs: NTU [-] >= 0; C_r = C_min/C_max [-] in [0, 1].
%   Output: e [-].
%   Errors: dcct:eps_crossflow_unmixed:badInput.
%   Python twin: dcct.physics.drycooler.eps_crossflow_unmixed.
    if ~(NTU >= 0 && C_r >= 0 && C_r <= 1)
        error('dcct:eps_crossflow_unmixed:badInput', ...
            'eps_crossflow_unmixed: need NTU >= 0 and 0 <= C_r <= 1, got %g, %g', NTU, C_r);
    end
    if C_r == 0
        e = 1 - exp(-NTU);
    else
        e = 1 - exp(NTU^0.22 / C_r * expm1(-C_r * NTU^0.78));
    end
end
