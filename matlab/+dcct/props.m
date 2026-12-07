function p = props(fluid, T_C)
%PROPS Linearly interpolated fluid properties from the CoolProp tables (SPEC §5.1).
%   p = dcct.props(fluid, T_C)
%
%   Inputs:
%     fluid  table name, 'pg25' or 'water' [-]
%     T_C    bulk temperature [degC]; must lie inside the table range (0-80 degC)
%
%   Output struct p:
%     rho [kg/m^3], cp [J/(kg K)], k [W/(m K)], mu [Pa s]
%
%   Errors: dcct:props:outOfRange (never extrapolates), dcct:props:noTable.
%   MATLAB and Python read the same CSV, so both see identical properties.
%   Python twin: dcct.physics.props.props.
    table = load_table(fluid);
    T_grid_C = table(:, 1);
    if ~(T_C >= T_grid_C(1) && T_C <= T_grid_C(end))
        error('dcct:props:outOfRange', ...
            'props: T_C = %g degC is outside the %s table [%g, %g] degC; refusing to extrapolate', ...
            T_C, fluid, T_grid_C(1), T_grid_C(end));
    end
    names = {'rho', 'cp', 'k', 'mu'};
    p = struct();
    for i = 1:numel(names)
        p.(names{i}) = interp1(T_grid_C, table(:, i + 1), T_C, 'linear');
    end
end

function table = load_table(fluid)
    persistent cache
    if isempty(cache)
        cache = containers.Map();
    end
    if ~isKey(cache, fluid)
        repo_root = fileparts(fileparts(fileparts(mfilename('fullpath'))));
        file = fullfile(repo_root, 'data', 'properties', [fluid '.csv']);
        if ~isfile(file)
            error('dcct:props:noTable', 'props: no property table %s', file);
        end
        cache(fluid) = readmatrix(file, 'NumHeaderLines', 1);
    end
    table = cache(fluid);
end
