classdef TestLeakage < matlab.unittest.TestCase
    % dcct.leakage: Appendix A leakage points, V13 root-in-bracket, error paths (SPEC §5.3, D14).
    % Mirrors tests/test_leakage.py.

    properties (Constant)
        REL_TOL = 1e-3
        E9_ABS_K = 1e-8  % fzero tol_K is 1e-9 K; |h'| <= 1 so |h(T_j)| is below this
        LPM_TO_M3S = 1 / 60000
        % Appendix A: [T_in_C, T_j_C, P_gpu_W]; props at 40 degC, 2 L/min, u = 1, TDP 1400 W.
        APPENDIX_A_POINTS = [25, 74.36, 1374.8; 35, 85.29, 1400.7; 45, 96.36, 1430.7]
    end

    properties
        cfg
        fluid_40C
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            tc.cfg = dcct.load_config();
            tc.fluid_40C = dcct.props('pg25', 40.0);
        end
    end

    methods
        function R = rTotal(tc, V_lpm)
            R = dcct.plate_thermal(tc.cfg.plate, tc.fluid_40C, V_lpm * tc.LPM_TO_M3S).R_total_KW;
        end
    end

    methods (Test)
        function appendixAPoints(tc)
            R = tc.rTotal(2.0);
            for i = 1:size(tc.APPENDIX_A_POINTS, 1)
                p = tc.APPENDIX_A_POINTS(i, :);
                out = dcct.leakage(p(1), R, 1, tc.cfg.gpu_tdp_W, tc.cfg.leakage);
                tc.verifyEqual(out.T_j_C, p(2), 'RelTol', tc.REL_TOL);
                tc.verifyEqual(out.P_gpu_W, p(3), 'RelTol', tc.REL_TOL);
                % Appendix A text: kappa ~ 0.08-0.10 (compared at 2 s.f.).
                k2 = round(out.kappa, 2);
                tc.verifyTrue(k2 >= 0.08 && k2 <= 0.10);
            end
        end

        function powerEqualsTdpAtReferenceTemperature(tc)
            R = tc.rTotal(2.0);
            leak = tc.cfg.leakage;
            tdp = tc.cfg.gpu_tdp_W;
            out = dcct.leakage(leak.T_ref_C - tdp * R, R, 1, tdp, leak);
            tc.verifyEqual(out.T_j_C, leak.T_ref_C, 'AbsTol', 1e-5);
            tc.verifyEqual(out.P_gpu_W, tdp, 'RelTol', 1e-8);
        end

        function solutionSatisfiesE9(tc)
            R = tc.rTotal(2.0);
            out = dcct.leakage(35, R, 1, tc.cfg.gpu_tdp_W, tc.cfg.leakage);
            tc.verifyEqual(out.T_j_C, 35 + out.P_gpu_W * R, 'AbsTol', tc.E9_ABS_K);
            tc.verifyLessThanOrEqual(out.residual_K, tc.E9_ABS_K);
        end

        function feedbackGainIsDTjDTin(tc)
            % feedback_gain = 1/(1 - kappa) = dT_j/dT_in (implicit differentiation of E9).
            R = tc.rTotal(2.0);
            tdp = tc.cfg.gpu_tdp_W;
            leak = tc.cfg.leakage;
            out = dcct.leakage(35, R, 1, tdp, leak);
            dT = 1e-3;
            slope = (dcct.leakage(35 + dT, R, 1, tdp, leak).T_j_C ...
                - dcct.leakage(35 - dT, R, 1, tdp, leak).T_j_C) / (2 * dT);
            tc.verifyEqual(out.feedback_gain, 1 / (1 - out.kappa), 'RelTol', 1e-12);
            tc.verifyEqual(slope, out.feedback_gain, 'RelTol', 1e-5);
        end

        function v13RootInBracketAndStable(tc)
            % V13 (D14): root found in the bracket [T_in, T*] and kappa < 1 at the root.
            for V_lpm = [0.5, 1, 2, 3]
                R = tc.rTotal(V_lpm);
                for T_in_C = [15, 25, 35, 45, 55]
                    for u = [0.3, 0.65, 1]
                        out = dcct.leakage(T_in_C, R, u, tc.cfg.gpu_tdp_W, tc.cfg.leakage);
                        tc.verifyGreaterThan(out.T_j_C, T_in_C);
                        tc.verifyLessThan(out.kappa, 1);  % equivalent to T_j < T*
                        tc.verifyLessThanOrEqual(out.residual_K, tc.E9_ABS_K);
                    end
                end
            end
        end

        function strongFeedbackWithSteadyStateIsNotAFalseAlarm(tc)
            % beta = 1/K: a steady state exists; the old per-iterate kappa check raised (D13).
            leak = tc.cfg.leakage;
            leak.beta_perK = 1;
            out = dcct.leakage(35, 0.036, 1, tc.cfg.gpu_tdp_W, leak);
            tc.verifyLessThan(out.kappa, 1);
            tc.verifyEqual(out.T_j_C, 35 + out.P_gpu_W * 0.036, 'AbsTol', 1e-6);
        end

        function runawayThresholdIsExact(tc)
            cases = [0.3, 1; 0.3, 0.3; 2.0, 1];  % [V_lpm, u]
            for i = 1:size(cases, 1)
                R = tc.rTotal(cases(i, 1));
                u = cases(i, 2);
                T_thr = dcct.leakage(0, R, u, tc.cfg.gpu_tdp_W, tc.cfg.leakage).T_in_runaway_C;
                below = dcct.leakage(T_thr - 1e-6, R, u, tc.cfg.gpu_tdp_W, tc.cfg.leakage);
                tc.verifyLessThan(below.kappa, 1);
                tc.verifyEqual(below.T_j_C, T_thr - 1e-6 + below.P_gpu_W * R, 'AbsTol', 1e-6);
                tc.verifyError(@() dcct.leakage(T_thr + 1e-6, R, u, tc.cfg.gpu_tdp_W, ...
                    tc.cfg.leakage), 'dcct:leakage:thermalRunaway');
            end
        end

        function noLeakageFeedbackReducesToE9(tc)
            leak = tc.cfg.leakage;
            leak.f_leak = 0;
            out = dcct.leakage(35, 0.036, 1, tc.cfg.gpu_tdp_W, leak);
            tc.verifyEqual(out.T_j_C, 35 + tc.cfg.gpu_tdp_W * 0.036, 'RelTol', 1e-12);
            tc.verifyEqual(out.T_in_runaway_C, Inf);
        end

        function temperatureIndependentLeakageWhenBetaIsZero(tc)
            % beta = 0, f_leak > 0: leakage is constant f*TDP, no feedback (kappa = 0).
            leak = tc.cfg.leakage;
            leak.beta_perK = 0;
            tdp = tc.cfg.gpu_tdp_W;
            out = dcct.leakage(35, 0.036, 0.5, tdp, leak);
            P_expected_W = 0.5 * (1 - leak.f_leak) * tdp + leak.f_leak * tdp;
            tc.verifyEqual(out.P_gpu_W, P_expected_W, 'RelTol', 1e-12);
            tc.verifyEqual(out.T_j_C, 35 + 0.036 * P_expected_W, 'RelTol', 1e-12);
            tc.verifyEqual(out.kappa, 0);
            tc.verifyEqual(out.feedback_gain, 1);
        end

        function thresholdEqualityIsRunaway(tc)
            % D14: at T_in = T_in_runaway the roots merge at T* (kappa = 1); counted as runaway.
            R = tc.rTotal(0.3);
            T_thr = dcct.leakage(0, R, 1, tc.cfg.gpu_tdp_W, tc.cfg.leakage).T_in_runaway_C;
            tc.verifyError(@() dcct.leakage(T_thr, R, 1, tc.cfg.gpu_tdp_W, tc.cfg.leakage), ...
                'dcct:leakage:thermalRunaway');
        end

        function withinRoundingOfThresholdNeverReturnsKappaGe1(tc)
            % A few ulps below T_in_runaway the root may come out with kappa >= 1; that must
            % raise runaway, never return a bad gain.
            cases = [0.079, 1; 0.079, 0.3; 0.2, 0.5; 0.036, 1];  % [R_total_KW, u]
            for i = 1:size(cases, 1)
                R = cases(i, 1);
                u = cases(i, 2);
                T_in_C = dcct.leakage(-1e3, R, u, tc.cfg.gpu_tdp_W, tc.cfg.leakage).T_in_runaway_C;
                for k = 1:3
                    T_in_C = T_in_C - eps(T_in_C);
                    try
                        out = dcct.leakage(T_in_C, R, u, tc.cfg.gpu_tdp_W, tc.cfg.leakage);
                    catch err
                        tc.verifyEqual(err.identifier, 'dcct:leakage:thermalRunaway');
                        continue
                    end
                    tc.verifyLessThan(out.kappa, 1);
                    tc.verifyTrue(isfinite(out.feedback_gain) && out.feedback_gain >= 1);
                end
            end
        end

        function inletAboveTStarIsRunaway(tc)
            tc.verifyError(@() dcct.leakage(400, 0.036, 0, tc.cfg.gpu_tdp_W, tc.cfg.leakage), ...
                'dcct:leakage:thermalRunaway');
        end

        function idleAndSubzeroInletSolve(tc)
            for c = [35, 0; -40, 1]'  % columns: [T_in_C; u]
                out = dcct.leakage(c(1), 0.036, c(2), tc.cfg.gpu_tdp_W, tc.cfg.leakage);
                tc.verifyGreaterThan(out.T_j_C, c(1));
                tc.verifyLessThan(out.kappa, 1);
                tc.verifyEqual(out.T_j_C, c(1) + out.P_gpu_W * 0.036, 'AbsTol', tc.E9_ABS_K);
            end
        end

        function lowFlowHotInletIsThermalRunaway(tc)
            tc.verifyError(@() dcct.leakage(45, tc.rTotal(0.3), 1, tc.cfg.gpu_tdp_W, ...
                tc.cfg.leakage), 'dcct:leakage:thermalRunaway');
        end

        function noConvergenceRaises(tc)
            leak = tc.cfg.leakage;
            leak.max_iter = 1;
            tc.verifyError(@() dcct.leakage(35, 0.036, 1, tc.cfg.gpu_tdp_W, leak), ...
                'dcct:leakage:noConvergence');
        end

        function badInputRaises(tc)
            tc.verifyError(@() dcct.leakage(35, 0, 1, 1400, tc.cfg.leakage), 'dcct:leakage:badInput');
            tc.verifyError(@() dcct.leakage(35, 0.036, -0.1, 1400, tc.cfg.leakage), ...
                'dcct:leakage:badInput');
            tc.verifyError(@() dcct.leakage(35, 0.036, 1, 0, tc.cfg.leakage), 'dcct:leakage:badInput');
            for T_in_C = [NaN, Inf, -Inf]
                tc.verifyError(@() dcct.leakage(T_in_C, 0.036, 1, 1400, tc.cfg.leakage), ...
                    'dcct:leakage:badInput');
            end
            bad = {'f_leak', 1; 'f_leak', -0.1; 'beta_perK', -0.01};
            for i = 1:size(bad, 1)
                leak = tc.cfg.leakage;
                leak.(bad{i, 1}) = bad{i, 2};
                tc.verifyError(@() dcct.leakage(35, 0.036, 1, 1400, leak), 'dcct:leakage:badInput');
            end
        end
    end
end
