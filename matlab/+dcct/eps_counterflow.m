function eps = eps_counterflow(NTU, C_r, Cr_equal_tol)
%EPS_COUNTERFLOW Counterflow effectiveness (SPEC §5.5).
%   eps = dcct.eps_counterflow(NTU, C_r, Cr_equal_tol)
%
%   eps = (1 - exp(-NTU(1-C_r)))/(1 - C_r*exp(-NTU(1-C_r))); NTU/(1 + NTU) if |1 - C_r| < tol.
%
%   Inputs:
%     NTU           number of transfer units [-], >= 0
%     C_r           capacity ratio C_min/C_max [-], in [0, 1]
%     Cr_equal_tol  |1 - C_r| below which the balanced branch is used [-]
%   Output: eps [-].
%   Errors: dcct:eps_counterflow:badInput.
%   Python twin: dcct.physics.cdu_hx.eps_counterflow.
    if ~(NTU >= 0 && C_r >= 0 && C_r <= 1)
        error('dcct:eps_counterflow:badInput', ...
            'eps_counterflow: need NTU >= 0 and 0 <= C_r <= 1, got %g, %g', NTU, C_r);
    end
    if abs(1 - C_r) < Cr_equal_tol
        eps = NTU / (1 + NTU);
        return
    end
    x = exp(-NTU * (1 - C_r));
    eps = (1 - x) / (1 - C_r * x);
end
