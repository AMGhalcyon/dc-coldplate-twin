classdef TestSpreading < matlab.unittest.TestCase
    % dcct.spreading: V2 limits and golden-case E7 intermediates (SPEC §5.2 E7, §8,
    % physics.md). Mirrors tests/test_spreading.py.

    properties (Constant)
        REL_TOL = 1e-3   % V2 / V4
        K_S = 390
        % Golden case: A_src 40x40 mm, A_p 60x60 mm, t_b 2 mm, h_eff from R_conv.
        GOLDEN_ARGS = {0.040 * 0.040, 0.060 * 0.060, 2.0e-3, 390, 1 / (0.0047471 * 0.0036)}
        GOLDEN = struct('r1_m', 22.568e-3, 'r2_m', 33.851e-3, 'eps', 0.66667, ...
            'tau', 0.059082, 'Bi', 5.0790, 'lambda', 3.9879, 'Phi', 0.86025, ...
            'psi_max', 0.18400, 'R_base_KW', 0.011795)
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
        end
    end

    methods (Test)
        function v2FullCoverageIsOneDimensional(tc)
            A_p = 0.0036;
            t_b = 2.0e-3;
            out = dcct.spreading(A_p, A_p, t_b, tc.K_S, 5.0e4);
            tc.verifyEqual(out.R_base_KW, t_b / (tc.K_S * A_p), 'RelTol', tc.REL_TOL);
        end

        function v2HalfSpaceLimit(tc)
            % eps -> 0, tau -> inf, Bi -> inf with eps*tau -> 0: isoflux disc on a half-space.
            A_p = 1;
            r2 = sqrt(A_p / pi);
            out = dcct.spreading(1e-10 * A_p, A_p, r2, tc.K_S, 1e9 * tc.K_S / r2);
            tc.verifyEqual(out.eps, 1e-5, 'RelTol', 1e-9);
            tc.verifyEqual(out.R_base_KW, 1 / (pi * tc.K_S * out.r1_m), 'RelTol', tc.REL_TOL);
        end

        function goldenIntermediates(tc)
            out = dcct.spreading(tc.GOLDEN_ARGS{:});
            keys = fieldnames(tc.GOLDEN);
            for i = 1:numel(keys)
                tc.verifyEqual(out.(keys{i}), tc.GOLDEN.(keys{i}), 'RelTol', tc.REL_TOL, keys{i});
            end
        end

        function nonpositiveInputRaises(tc)
            for i = 1:5
                args = tc.GOLDEN_ARGS;
                args{i} = 0;
                tc.verifyError(@() dcct.spreading(args{:}), 'dcct:spreading:badInput');
            end
        end

        function sourceLargerThanPlateRaises(tc)
            tc.verifyError(@() dcct.spreading(0.004, 0.0036, 2.0e-3, tc.K_S, 5.0e4), ...
                'dcct:spreading:badInput');
        end
    end
end
