function out = plate_thermal(plate, fluid, V_plate_m3s)
%PLATE_THERMAL Junction-to-inlet resistance chain of one cold plate (SPEC §5.2, E7-E9).
%   out = dcct.plate_thermal(plate, fluid, V_plate_m3s)
%
%   dcct.coldplate (E1-E6, E10) plus base/spreading (E7), TIM and R_jc (E8), series sum (E9).
%
%   Inputs:
%     plate        cfg.plate; besides the coldplate fields uses t_b_m, A_src_W_m, A_src_L_m [m],
%                  R_jc_KW [K/W], R_tim_Kcm2W [K cm^2/W]
%     fluid        dcct.props output: rho [kg/m^3], cp [J/(kg K)], k [W/(m K)], mu [Pa s]
%     V_plate_m3s  volumetric flow through this plate [m^3/s], > 0
%
%   Output: coldplate struct plus h_eff_Wm2K [W/(m^2 K)] and, in [K/W], R_base_KW (E7),
%     R_TIM_KW, R_jc_KW (E8), R_plate_KW = R_base + R_conv + R_cal (lid -> inlet) and
%     R_total_KW = R_jc + R_TIM + R_plate (E9; T_j = T_in + Q*R_total).
%
%   Errors: from dcct.coldplate and dcct.spreading.
%   Python twin: dcct.physics.plate_thermal.plate_thermal (same field names).
    KCM2_TO_KM2 = 1e-4;  % E8 unit trap: config stores R''_TIM in K cm^2/W

    out = dcct.coldplate(plate, fluid, V_plate_m3s);
    A_p_m2 = plate.W_m * plate.L_m;
    A_src_m2 = plate.A_src_W_m * plate.A_src_L_m;
    out.h_eff_Wm2K = 1 / (out.R_conv_KW * A_p_m2);
    sp = dcct.spreading(A_src_m2, A_p_m2, plate.t_b_m, plate.k_s_WmK, out.h_eff_Wm2K);
    out.R_base_KW = sp.R_base_KW;
    out.R_TIM_KW = plate.R_tim_Kcm2W * KCM2_TO_KM2 / A_src_m2;
    out.R_jc_KW = plate.R_jc_KW;
    out.R_plate_KW = out.R_base_KW + out.R_conv_KW + out.R_cal_KW;
    out.R_total_KW = plate.R_jc_KW + out.R_TIM_KW + out.R_plate_KW;
end
