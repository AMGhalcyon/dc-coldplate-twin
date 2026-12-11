function h_Jkg = enthalpy(fluid, T_C)
%ENTHALPY Specific enthalpy h(T) = integral of cp dT from the table's first node (D20).
%   h_Jkg = dcct.enthalpy(fluid, T_C)
%
%   Exact integral of the linearly interpolated cp: on interval i,
%   h = H_i + cp_i*d + s_i*d^2/2 with d = T - T_i and s_i the cp slope.
%
%   Inputs:
%     fluid  table name [-]
%     T_C    temperature [degC], inside the table range
%   Output: h_Jkg [J/kg], relative to h(T_0) = 0.
%   Errors: dcct:props:outOfRange.
%   Python twin: dcct.physics.props.enthalpy.
    [table, h_nodes] = property_table(fluid);
    T_grid_C = table(:, 1);
    cp = table(:, 3);
    if ~(T_C >= T_grid_C(1) && T_C <= T_grid_C(end))
        error('dcct:props:outOfRange', ...
            'enthalpy: T_C = %g degC is outside the %s table [%g, %g] degC; refusing to extrapolate', ...
            T_C, fluid, T_grid_C(1), T_grid_C(end));
    end
    i = min(find(T_grid_C <= T_C, 1, 'last'), numel(T_grid_C) - 1);
    d = T_C - T_grid_C(i);
    slope = (cp(i + 1) - cp(i)) / (T_grid_C(i + 1) - T_grid_C(i));
    h_Jkg = h_nodes(i) + cp(i) * d + slope * d * d / 2;
end
