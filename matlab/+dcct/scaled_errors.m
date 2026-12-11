function out = scaled_errors(test, ref, names)
%SCALED_ERRORS |test - ref|/scale per output for V9 and V6 (decisions.md D20 item 15).
%   out = dcct.scaled_errors(test, ref, names)
%
%   Pass when every value is <= the tolerance. Scale from dcct.output_scale. NaN in both (e.g.
%   T_coil_out_C in chiller mode) counts as equal (0); NaN in only one, or a non-zero difference
%   on a zero scale, gives Inf.
%
%   Inputs: test, ref  output structs; names  cell array of field names.
%   Output: struct with one field per name [-].
%   Python twin: dcct.physics.compare.scaled_errors.
    out = struct();
    for i = 1:numel(names)
        k = names{i};
        a = test.(k);
        b = ref.(k);
        if isnan(a) || isnan(b)
            out.(k) = Inf;
            if isnan(a) && isnan(b)
                out.(k) = 0;
            end
        else
            out.(k) = ratio(abs(a - b), dcct.output_scale(k, ref));
        end
    end
end

function r = ratio(diff, scale)
    if diff == 0
        r = 0;
    elseif scale > 0
        r = diff / scale;
    else
        r = Inf;
    end
end
