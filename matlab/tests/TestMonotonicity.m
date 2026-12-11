classdef TestMonotonicity < matlab.unittest.TestCase
    % V7 (SPEC §8; decisions.md D23). T_j_max rises with u, T_fws_set and R''_TIM and falls
    % with V_fws_frac; the rise T_j_max - T_tcs_sup falls with s_tcs (T_j_max itself is not
    % monotone in s_tcs). Mirrors tests/test_monotonicity.py with fixed pairs on the 16 Sobol
    % points: a step of 5 % of the input's range, downwards when upwards would leave it.

    properties (TestParameter)
        name = {'u', 'T_fws_set', 'R_tim_Kcm2W', 's_tcs', 'V_fws_frac'};
    end

    properties
        cfg
        bounds
    end

    methods (TestClassSetup)
        function setup(tc)
            here = fileparts(mfilename('fullpath'));
            tc.applyFixture(matlab.unittest.fixtures.PathFixture(fileparts(here)));
            tc.applyFixture(matlab.unittest.fixtures.PathFixture(here));  % sobol_cases16
            tc.cfg = dcct.load_config();
            tc.bounds = jsondecode(fileread(fullfile(fileparts(fileparts(here)), 'config', ...
                'sampling_bounds.json')));
        end
    end

    methods (Test)
        function junctionTemperatureIsMonotonic(tc, name)
            b = tc.bounds.(name);
            direction = 1 - 2 * any(strcmp(name, {'s_tcs', 'V_fws_frac'}));
            % Two independent solves, each within about tol_K of its true value (validation.md V7).
            tol_K = 2 * tc.cfg.solver.tol_K;
            cases = sobol_cases16(tc.cfg.golden_rack_inputs);
            skipped = 0;
            for i = 1:numel(cases)
                x = cases{i}.(name);
                step = 0.05 * (b.max - b.min);
                if x + step > b.max
                    step = -step;
                end
                pair = sort([x, x + step]);
                if direction < 0
                    pair = flip(pair);  % pair = [cool hot]
                end
                g = cases{i};
                g.(name) = pair(1);
                T_cool = tc.temperature(g, name);
                g.(name) = pair(2);
                T_hot = tc.temperature(g, name);
                where = sprintf('%s case %d: cool %.6g, hot %.6g', name, i, pair(1), pair(2));
                % NaN = no steady state: allowed on the hot side, a failure on the cool side only.
                if isnan(T_cool)
                    tc.verifyTrue(isnan(T_hot), ['only the cooler point fails; ' where]);
                    skipped = skipped + 1;
                elseif ~isnan(T_hot)
                    tc.verifyGreaterThanOrEqual(T_hot - T_cool, -tol_K, where);
                end
            end
            tc.verifyLessThan(skipped / numel(cases), 0.2);
        end
    end

    methods
        function T = temperature(tc, inputs, name)
            % T_j_max [degC], or for s_tcs the rise T_j_max - T_tcs_sup [K]; NaN when there is
            % no steady state inside the property table.
            try
                o = dcct.solve_rack(inputs, tc.cfg);
            catch err
                if ~any(strcmp(err.identifier, ...
                        {'dcct:leakage:thermalRunaway', 'dcct:props:outOfRange'}))
                    rethrow(err);
                end
                T = NaN;
                return
            end
            T = o.T_j_max;
            if strcmp(name, 's_tcs')
                T = T - o.T_tcs_sup;
            end
        end
    end
end
