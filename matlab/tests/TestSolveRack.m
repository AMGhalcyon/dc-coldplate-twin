classdef TestSolveRack < matlab.unittest.TestCase
    % solve_rack / solve_rack_batch (SPEC §6; D20): golden rack, validation, batch statuses, V5.
    % Mirrors tests/test_solve_rack.py (V5 and V9 on 16 MATLAB Sobol points plus golden; the
    % 1024-point V5 sweep runs in Python under -m slow).

    properties
        cfg
        golden
        out
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            tc.cfg = dcct.load_config();
            tc.golden = tc.cfg.golden_rack_inputs;
            tc.out = dcct.solve_rack(tc.golden, tc.cfg);
        end
    end

    methods
        function verifyV5(tc, o)
            r = cell2mat(struct2cell(o.energy_residuals_W));  % base MATLAB (CI has no toolboxes)
            tc.verifyLessThan(max(r), 1e-6 * o.P_IT_W);
        end

        function cases = sobolCases(tc)
            % 16 points over the SPEC §9 ranges: net(sobolset(9, 'Skip', 1), 16), stored as
            % constants (exact dyadic fractions) because CI runs base MATLAB without the
            % Statistics and Machine Learning Toolbox.
            x = [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5
                0.25, 0.75, 0.25, 0.75, 0.25, 0.75, 0.25, 0.75, 0.75
                0.75, 0.25, 0.75, 0.25, 0.75, 0.25, 0.75, 0.25, 0.25
                0.125, 0.625, 0.875, 0.875, 0.625, 0.125, 0.375, 0.375, 0.875
                0.625, 0.125, 0.375, 0.375, 0.125, 0.625, 0.875, 0.875, 0.375
                0.375, 0.375, 0.625, 0.125, 0.875, 0.875, 0.125, 0.625, 0.125
                0.875, 0.875, 0.125, 0.625, 0.375, 0.375, 0.625, 0.125, 0.625
                0.0625, 0.9375, 0.6875, 0.3125, 0.1875, 0.0625, 0.4375, 0.5625, 0.8125
                0.5625, 0.4375, 0.1875, 0.8125, 0.6875, 0.5625, 0.9375, 0.0625, 0.3125
                0.3125, 0.1875, 0.9375, 0.5625, 0.4375, 0.8125, 0.1875, 0.3125, 0.0625
                0.8125, 0.6875, 0.4375, 0.0625, 0.9375, 0.3125, 0.6875, 0.8125, 0.5625
                0.1875, 0.3125, 0.3125, 0.6875, 0.5625, 0.1875, 0.0625, 0.9375, 0.1875
                0.6875, 0.8125, 0.8125, 0.1875, 0.0625, 0.6875, 0.5625, 0.4375, 0.6875
                0.4375, 0.5625, 0.0625, 0.4375, 0.8125, 0.9375, 0.3125, 0.1875, 0.9375
                0.9375, 0.0625, 0.5625, 0.9375, 0.3125, 0.4375, 0.8125, 0.6875, 0.4375
                0.03125, 0.53125, 0.40625, 0.21875, 0.46875, 0.28125, 0.96875, 0.28125, 0.09375];
            lo = [0.1, -10, 0.2, 15, 0.3, 0.4, 0.01, 0.7];
            hi = [1.0, 45, 0.7, 45, 1.0, 1.2, 0.10, 1.0];
            names = {'u', 'T_amb', 'RH_room', 'T_fws_set', 's_tcs', 'V_fws_frac', ...
                'R_tim_Kcm2W', 'phi_UA'};
            cases = cell(1, size(x, 1));
            for i = 1:size(x, 1)
                g = tc.golden;
                for j = 1:8
                    g.(names{j}) = lo(j) + x(i, j) * (hi(j) - lo(j));
                end
                g.gpus_in_series = 1 + (x(i, 9) >= 0.5);
                cases{i} = g;
            end
        end

        function g = with(tc, varargin)
            g = tc.golden;
            for i = 1:2:numel(varargin)
                g.(varargin{i}) = varargin{i + 1};
            end
        end
    end

    methods (Test)
        function goldenConvergesAndClosesEnergy(tc)
            o = tc.out;
            tc.verifyTrue(o.converged);
            tc.verifyEqual(o.iterations, numel(o.residual_history_K));
            tc.verifyLessThan(o.residual_history_K(end), 1e-6);
            tc.verifyV5(o);
        end

        function goldenIsNearDesignPoint(tc)
            o = tc.out;
            tc.verifyEqual(o.T_tcs_sup, 35.0, 'AbsTol', 0.2);
            tc.verifyEqual(o.V_tcs_lpm, 180.0, 'RelTol', 0.01);
            tc.verifyTrue(o.feasible && o.all_laminar);
            tc.verifyEqual(o.P_cool_W, o.W_pump_tcs_W + o.W_pump_fws_W + o.W_fan_W ...
                + o.W_chiller_W, 'RelTol', 1e-14);
        end

        function topologyTwoInSeries(tc)
            o = dcct.solve_rack(tc.with('gpus_in_series', 2), tc.cfg);
            tc.verifyNumElements(o.T_j_C, 2);
            tc.verifyV5(o);
        end

        function wClassInputOverridesConfig(tc)
            tc.verifyTrue(dcct.solve_rack(tc.with('w_class', 'W17'), tc.cfg).C3);
            tc.verifyFalse(dcct.solve_rack(tc.with('w_class', 'W45'), tc.cfg).C3);
        end

        function badInputsError(tc)
            id = 'dcct:solve_rack:badInput';
            tc.verifyError(@() dcct.solve_rack(tc.with('s_tcs', 0.29), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(tc.with('s_tcs', 1.01), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(rmfield(tc.golden, 'T_amb'), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(tc.with('u', NaN), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(tc.with('u', -0.1), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(tc.with('V_fws_frac', 0), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(tc.with('u', 1.1), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(tc.with('RH_room', 0), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(tc.with('RH_room', 1.2), tc.cfg), id);
            tc.verifyError(@() dcct.solve_rack(tc.with('w_class', 'W99'), tc.cfg), id);
            for n_s = [0, 1.9999999, 2.5]  % code review M2
                tc.verifyError(@() dcct.solve_rack(tc.with('gpus_in_series', n_s), tc.cfg), id);
            end
        end

        function zeroUtilisationSolves(tc)
            % Code review M1: zero-heat CPU plates gave few-ulp cp_mean spans.
            for T = [12, 30]
                o = dcct.solve_rack(tc.with('u', 0, 'T_fws_set', T, 'T_amb', 20), tc.cfg);
                tc.verifyTrue(o.converged && o.T_j_max > T);
                tc.verifyV5(o);
            end
        end

        function v5AtLowLoadHighFlowCorner(tc)
            % Code review L2: residual ~ C_tcs*tol_K, largest relative to Q at u = 0.1, s_tcs = 1.
            for T = [15, 45]
                tc.verifyV5(dcct.solve_rack(tc.with('u', 0.1, 's_tcs', 1, 'T_fws_set', T, ...
                    'V_fws_frac', 1.2), tc.cfg));
            end
        end

        function notConvergedErrors(tc)
            c = tc.cfg;
            c.solver.max_iter = 2;
            tc.verifyError(@() dcct.solve_rack(tc.golden, c), 'dcct:solve_rack:notConverged');
        end

        function batchStatuses(tc)
            oor = tc.with('T_fws_set', 40, 's_tcs', 0.3, 'gpus_in_series', 2, ...
                'R_tim_Kcm2W', 0.1, 'phi_UA', 0.7, 'V_fws_frac', 0.4, 'T_amb', 45);
            run = tc.with('R_tim_Kcm2W', 1.0);
            b = dcct.solve_rack_batch(struct2table([tc.golden; oor; run]), tc.cfg);
            tc.verifyEqual(b.status, ["ok"; "out_of_property_range"; "runaway"]);
            tc.verifyEqual(b.converged, [true; false; false]);
            tc.verifyEqual(b.feasible, [1; 0; 0]);
            tc.verifyEqual([b.C4(2), b.C1(3)], [1, 1]);
            tc.verifyTrue(all(isnan([b.T_j_max(2), b.P_IT_W(3), b.C1(2), b.C4(3)])));
            tc.verifyEqual(b.T_j_max(1), tc.out.T_j_max);
            s = b.Properties.UserData.status_summary.out_of_property_range;
            tc.verifyEqual([s.count, s.share], [1, 1 / 3]);
        end

        function batchNotConvergedRow(tc)
            c = tc.cfg;
            c.solver.max_iter = 2;
            b = dcct.solve_rack_batch(struct2table(tc.golden), c);
            tc.verifyEqual(b.status, "not_converged");
            tc.verifyTrue(all(isnan([b.C1, b.C4, b.feasible])));
        end

        function batchPropagatesOtherErrors(tc)
            tc.verifyError(@() dcct.solve_rack_batch(struct2table(tc.with('s_tcs', 0.1)), ...
                tc.cfg), 'dcct:solve_rack:badInput');
        end

        function v5EnergyClosureSweep(tc)
            cases = tc.sobolCases();
            for i = 1:numel(cases)
                g = cases{i};
                try
                    o = dcct.solve_rack(g, tc.cfg);
                catch err
                    tc.verifyTrue(any(strcmp(err.identifier, ...
                        {'dcct:props:outOfRange', 'dcct:leakage:thermalRunaway'})), err.identifier);
                    continue
                end
                tc.verifyV5(o);
            end
        end

        function d22PCoolContinuousAtGoldenPartialChillerSwitch(tc)
            lo = 38.0;
            hi = 43.0;
            for i = 1:45
                mid = (lo + hi) / 2;
                if strcmp(dcct.solve_rack(tc.with('T_amb', mid), tc.cfg).mode, 'partial')
                    lo = mid;
                else
                    hi = mid;
                end
            end
            a = dcct.solve_rack(tc.with('T_amb', lo), tc.cfg);
            b = dcct.solve_rack(tc.with('T_amb', hi), tc.cfg);
            tc.verifyEqual({a.mode, b.mode}, {'partial', 'chiller'});
            tc.verifyEqual(lo, 40.69, 'AbsTol', 0.01);
            tc.verifyGreaterThan(b.T_dc_in_C, hi + 2);
            tc.verifyEqual(a.P_cool_W, b.P_cool_W, 'AbsTol', 0.05);
        end

        function v9ToleranceIndependence(tc)
            % Scaled criterion (owner, D20 item 15): |dx| <= 1e-6*scale_x; tolerances unchanged.
            tight = tc.cfg;
            tight.solver.tol_K = tight.solver.tol_K / 100;
            tight.leakage.tol_K = tight.leakage.tol_K / 100;
            tight.hydraulics.tol_m3s = tight.hydraulics.tol_m3s / 100;
            tight.drycooler.tol_dimless = tight.drycooler.tol_dimless / 100;
            tight.drycooler.tol_K = tight.drycooler.tol_K / 100;
            names = {'T_j_max', 'T_tcs_sup', 'T_tcs_ret', 'T_fws_ret', 'V_tcs_lpm', 'V_fws_lpm', ...
                'dp_tcs_kPa', 's_fws', 's_fan', 'P_IT_W', 'W_pump_tcs_W', 'W_pump_fws_W', ...
                'W_fan_W', 'W_chiller_W', 'P_cool_W', 'P_total_W', 'pPUE_cool', 'Re_max', ...
                'kappa_max', 'T_coil_out_C'};
            cases = [{tc.golden, tc.with('T_amb', 24.97)}, tc.sobolCases()];
            checked = 0;
            for i = 1:numel(cases)
                try
                    a = dcct.solve_rack(cases{i}, tc.cfg);
                catch err
                    tc.verifyTrue(any(strcmp(err.identifier, ...
                        {'dcct:props:outOfRange', 'dcct:leakage:thermalRunaway'})), err.identifier);
                    continue
                end
                b = dcct.solve_rack(cases{i}, tight);
                tc.verifyEqual(a.mode, b.mode);
                e = cell2mat(struct2cell(dcct.scaled_errors(a, b, names)));
                tc.verifyLessThanOrEqual(max(e), 1e-6, sprintf('case %d', i));
                checked = checked + 1;
            end
            tc.verifyGreaterThanOrEqual(checked, 12);
        end
    end
end
