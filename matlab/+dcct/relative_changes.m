function out = relative_changes(test, ref, names)
%RELATIVE_CHANGES Plain |test - ref|/|ref| per output, for information only (validation.md V9).
%   out = dcct.relative_changes(test, ref, names)
%
%   NaN in both counts as 0, NaN in only one gives Inf (as dcct.scaled_errors); a non-zero
%   change of a zero reference gives Inf.
%   Inputs: test, ref  output structs; names  cell array of field names.
%   Output: struct with one field per name [-].
%   Python twin: dcct.physics.compare.relative_changes.
    out = struct();
    for i = 1:numel(names)
        k = names{i};
        a = test.(k);
        b = ref.(k);
        d = abs(a - b);
        if isnan(a) || isnan(b)
            out.(k) = Inf;
            if isnan(a) && isnan(b)
                out.(k) = 0;
            end
        elseif d == 0
            out.(k) = 0;
        elseif abs(b) > 0
            out.(k) = d / abs(b);
        else
            out.(k) = Inf;
        end
    end
end
