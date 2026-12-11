function T_C = enthalpy_inv(fluid, h_Jkg)
%ENTHALPY_INV Temperature from specific enthalpy, the exact inverse of dcct.enthalpy (D20).
%   T_C = dcct.enthalpy_inv(fluid, h_Jkg)
%
%   On interval i, solves H_i + cp_i*d + s_i*d^2/2 = h for d with the cancellation-free root
%   d = 2e/(cp_i + sqrt(cp_i^2 + 2*s_i*e)), e = h - H_i. h is strictly increasing (cp > 0), so
%   the interval and the root are unique; closed form, no iteration.
%
%   Inputs:
%     fluid  table name [-]
%     h_Jkg  specific enthalpy [J/kg], inside [h(T_0), h(T_N)]
%   Output: T_C [degC].
%   Errors: dcct:props:outOfRange.
%   Python twin: dcct.physics.props.enthalpy_inv.
    [table, h_nodes] = property_table(fluid);
    T_grid_C = table(:, 1);
    cp = table(:, 3);
    if ~(h_Jkg >= h_nodes(1) && h_Jkg <= h_nodes(end))
        error('dcct:props:outOfRange', ...
            'enthalpy_inv: h = %g J/kg is outside the %s table [%g, %g] degC; refusing to extrapolate', ...
            h_Jkg, fluid, T_grid_C(1), T_grid_C(end));
    end
    i = min(find(h_nodes <= h_Jkg, 1, 'last'), numel(T_grid_C) - 1);
    e = h_Jkg - h_nodes(i);
    slope = (cp(i + 1) - cp(i)) / (T_grid_C(i + 1) - T_grid_C(i));
    T_C = T_grid_C(i) + 2 * e / (cp(i) + sqrt(cp(i) * cp(i) + 2 * slope * e));
end
