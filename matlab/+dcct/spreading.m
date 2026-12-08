function out = spreading(A_src_m2, A_p_m2, t_b_m, k_s_WmK, h_eff_Wm2K)
%SPREADING Base conduction + maximum spreading resistance (SPEC §5.2, E7; Lee et al. 1995).
%   out = dcct.spreading(A_src_m2, A_p_m2, t_b_m, k_s_WmK, h_eff_Wm2K)
%
%   Inputs (square areas are mapped to equal-area circles):
%     A_src_m2    heat-source (lid) footprint [m^2], 0 < A_src_m2 <= A_p_m2
%     A_p_m2      plate (fin-array) area W*L [m^2]
%     t_b_m       base thickness [m]
%     k_s_WmK     base conductivity [W/(m K)]
%     h_eff_Wm2K  uniform fin-side heat-transfer coefficient 1/(R_conv*A_p) [W/(m^2 K)]
%
%   Output struct fields:
%     r1_m, r2_m [m]; eps, tau, Bi, lambda, Phi, psi_max [-];
%     R_base_KW [K/W] (1-D + spreading; do not add a separate 1-D term)
%
%   Errors: dcct:spreading:badInput.
%   Lee's closed form overstates the exact series by ~31 % at the golden case
%   (decisions.md D12). Python twin: dcct.physics.spreading.spreading (same field names).
    args = [A_src_m2, A_p_m2, t_b_m, k_s_WmK, h_eff_Wm2K];
    if ~all(args > 0)
        error('dcct:spreading:badInput', 'spreading: all inputs must be > 0');
    end
    if A_src_m2 > A_p_m2
        error('dcct:spreading:badInput', 'spreading: A_src_m2 = %g exceeds A_p_m2 = %g', ...
            A_src_m2, A_p_m2);
    end

    out.r1_m = sqrt(A_src_m2 / pi);
    out.r2_m = sqrt(A_p_m2 / pi);
    out.eps = out.r1_m / out.r2_m;
    out.tau = t_b_m / out.r2_m;
    out.Bi = h_eff_Wm2K * out.r2_m / k_s_WmK;
    out.lambda = pi + 1 / (out.eps * sqrt(pi));
    th = tanh(out.lambda * out.tau);
    out.Phi = (th + out.lambda / out.Bi) / (1 + (out.lambda / out.Bi) * th);
    out.psi_max = (out.eps * out.tau + (1 - out.eps) * out.Phi) / sqrt(pi);
    out.R_base_KW = out.psi_max / (sqrt(pi) * k_s_WmK * out.r1_m);
end
