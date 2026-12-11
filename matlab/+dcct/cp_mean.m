function cp_JkgK = cp_mean(fluid, T_a_C, T_b_C)
%CP_MEAN Mean specific heat over [T_a, T_b] as the enthalpy secant (D20).
%   cp_JkgK = dcct.cp_mean(fluid, T_a_C, T_b_C)
%
%   Inputs:
%     fluid         table name [-]
%     T_a_C, T_b_C  interval ends [degC], inside the table range, either order
%   Output: (h(T_b) - h(T_a))/(T_b - T_a) [J/(kg K)]; the point cp if T_a == T_b.
%   Evaluated without cancellation: dh is split at the table nodes into positive lengths times
%   mean cp (inside one interval, (cp(T_a) + cp(T_b))/2 exactly). Forming h(T_b) - h(T_a)
%   directly loses every digit when T_b - T_a is a few ulps (zero-heat plate at u = 0).
%   Errors: dcct:props:outOfRange.
%   Python twin: dcct.physics.props.cp_mean.
    [table, h_nodes] = property_table(fluid);
    T = table(:, 1);
    cp = table(:, 3);
    for x = [T_a_C, T_b_C]
        if ~(x >= T(1) && x <= T(end))
            error('dcct:props:outOfRange', ...
                'cp_mean: T_C = %g degC is outside the %s table [%g, %g] degC; refusing to extrapolate', ...
                x, fluid, T(1), T(end));
        end
    end
    if T_a_C == T_b_C
        cp_JkgK = dcct.props(fluid, T_a_C).cp;
        return
    end
    lo = min(T_a_C, T_b_C);
    hi = max(T_a_C, T_b_C);
    last = numel(T) - 1;
    i = min(find(T <= lo, 1, 'last'), last);
    j = min(find(T <= hi, 1, 'last'), last);
    cp_at = @(k, x) cp(k) + (cp(k + 1) - cp(k)) / (T(k + 1) - T(k)) * (x - T(k));
    if i == j
        cp_JkgK = (cp_at(i, lo) + cp_at(i, hi)) / 2;
        return
    end
    dh = (T(i + 1) - lo) * (cp_at(i, lo) + cp(i + 1)) / 2 + (h_nodes(j) - h_nodes(i + 1)) ...
        + (hi - T(j)) * (cp(j) + cp_at(j, hi)) / 2;
    cp_JkgK = dh / (hi - lo);
end
