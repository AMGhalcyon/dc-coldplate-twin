function out = solve_rack_batch(tbl, cfg)
%SOLVE_RACK_BATCH Row-wise dcct.solve_rack for dataset generation, keeping failed rows (SPEC §6, §9; D20).
%   out = dcct.solve_rack_batch(tbl, cfg)
%
%   Statuses: "ok"; "runaway" (dcct:leakage:thermalRunaway: outputs NaN, C1 = 1, infeasible;
%   D11); "out_of_property_range" (dcct:props:outOfRange on any pass: outputs NaN, C4 = 1,
%   infeasible; D20); "not_converged" (dcct:solve_rack:notConverged: outputs and flags NaN). Any
%   other error propagates. Flags and feasible are doubles (1 violated / 0 / NaN unknown).
%
%   Inputs: tbl  table, one row per case with the dcct.solve_rack input columns; cfg  full config.
%   Output: table = the inputs plus scalar outputs, status (string) and converged (logical);
%     out.Properties.UserData.status_summary.<status> = struct(count, share) (metadata for the
%     Day 8 sidecar).
%   Python twin: dcct.physics.solve_rack.solve_rack_batch.
    n = height(tbl);
    for i = n:-1:1
        rows(i) = batch_row(table2struct(tbl(i, :)), cfg);
    end
    out = [tbl, struct2table(rows(:))];
    summary = struct();
    for s = unique(out.status)'
        count = sum(out.status == s);
        summary.(char(s)) = struct('count', count, 'share', count / n);
    end
    out.Properties.UserData.status_summary = summary;
end

function r = batch_row(inputs, cfg)
    cols = {'T_j_max', 'T_tcs_sup', 'T_tcs_ret', 'T_fws_ret', 'V_tcs_lpm', 'V_fws_lpm', ...
        'dp_tcs_kPa', 's_fws', 's_fan', 'P_IT_W', 'W_pump_tcs_W', 'W_pump_fws_W', 'W_fan_W', ...
        'W_chiller_W', 'P_cool_W', 'P_total_W', 'pPUE_cool', 'Re_max', 'kappa_max', ...
        'T_coil_out_C', 'iterations'};
    flags = arrayfun(@(i) sprintf('C%d', i), 1:7, 'UniformOutput', false);
    try
        o = dcct.solve_rack(inputs, cfg);
    catch err
        switch err.identifier
            case 'dcct:leakage:thermalRunaway'
                status = "runaway"; flag = 'C1';
            case 'dcct:props:outOfRange'
                status = "out_of_property_range"; flag = 'C4';
            case 'dcct:solve_rack:notConverged'
                status = "not_converged"; flag = '';
            otherwise
                rethrow(err);
        end
        for k = cols
            r.(k{1}) = NaN;
        end
        for f = flags
            r.(f{1}) = NaN;
        end
        r.mode = "";
        r.coil_freeze_risk = NaN;
        r.feasible = NaN;
        if ~isempty(flag)
            r.(flag) = 1;
            r.feasible = 0;
        end
        r.status = status;
        r.converged = false;
        return
    end
    for k = cols
        r.(k{1}) = o.(k{1});
    end
    for f = flags
        r.(f{1}) = double(o.(f{1}));
    end
    r.mode = string(o.mode);
    r.coil_freeze_risk = double(o.coil_freeze_risk);
    r.feasible = double(o.feasible);
    r.status = "ok";
    r.converged = true;
end
