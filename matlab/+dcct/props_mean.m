function p = props_mean(fluid, T_a_C, T_b_C)
%PROPS_MEAN Properties of a component whose fluid runs from T_a to T_b (SPEC §5.1; D20).
%   p = dcct.props_mean(fluid, T_a_C, T_b_C)
%
%   rho, cp, k, mu (hence Pr) at the mean temperature (T_a + T_b)/2; cp_cal is the enthalpy
%   secant over [T_a, T_b], used only in caloric terms (R_cal, capacity rates).
%
%   Inputs:
%     fluid         table name [-]
%     T_a_C, T_b_C  inlet and outlet temperatures [degC], inside the table range
%   Output: dcct.props struct with cp_cal = dcct.cp_mean(fluid, T_a_C, T_b_C).
%   Errors: dcct:props:outOfRange.
%   Python twin: dcct.physics.props.props_mean.
    p = dcct.props(fluid, (T_a_C + T_b_C) / 2);
    p.cp_cal = dcct.cp_mean(fluid, T_a_C, T_b_C);
end
