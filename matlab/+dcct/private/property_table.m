function [table, h_nodes] = property_table(fluid)
%PROPERTY_TABLE Cached property table and enthalpy at its nodes (SPEC §5.1; decisions.md D20).
%   [table, h_nodes] = property_table(fluid)   (package-private helper)
%
%   table    columns T_C, rho, cp, k, mu from data/properties/<fluid>.csv
%   h_nodes  h at the table nodes [J/kg]: cumulative trapezoid of cp, exact for linearly
%            interpolated cp, h(T_0) = 0. Same construction as Python _enthalpy_nodes.
%   Errors: dcct:props:noTable.
    persistent tables nodes
    if isempty(tables)
        tables = containers.Map();
        nodes = containers.Map();
    end
    if ~isKey(tables, fluid)
        repo_root = fileparts(fileparts(fileparts(fileparts(mfilename('fullpath')))));
        file = fullfile(repo_root, 'data', 'properties', [fluid '.csv']);
        if ~isfile(file)
            error('dcct:props:noTable', 'props: no property table %s', file);
        end
        t = readmatrix(file, 'NumHeaderLines', 1);
        cp = t(:, 3);
        tables(fluid) = t;
        nodes(fluid) = [0; cumsum((cp(1:end-1) + cp(2:end)) / 2 .* diff(t(:, 1)))];
    end
    table = tables(fluid);
    h_nodes = nodes(fluid);
end
