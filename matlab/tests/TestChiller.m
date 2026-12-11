classdef TestChiller < matlab.unittest.TestCase
    % Chiller Carnot-fraction model (SPEC §5.6, Appendix A). Mirrors tests/test_chiller.py.

    properties
        cfg
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            tc.cfg = dcct.load_config();
        end
    end

    methods (Test)
        function copMatchesAppendixA(tc)
            tc.verifyEqual(dcct.chiller(1000, 18, 35, tc.cfg).COP, 4.47, 'RelTol', 1e-3);
            tc.verifyEqual(dcct.chiller(1000, 19, 35, tc.cfg).COP, 4.63, 'RelTol', 1e-3);
        end

        function powerFallsAbout346PercentPerKelvin(tc)
            w18 = dcct.chiller(1000, 18, 35, tc.cfg).W_chiller_W;
            w19 = dcct.chiller(1000, 19, 35, tc.cfg).W_chiller_W;
            tc.verifyEqual(w19 / w18 - 1, -0.0346, 'AbsTol', 5e-5);
        end

        function lowLiftClippedAndFlaggedOnlyWhenRunning(tc)
            running = dcct.chiller(1000, 30, 0, tc.cfg);
            tc.verifyEqual(running.lift_K, tc.cfg.chiller.min_lift_K);
            tc.verifyTrue(running.lift_clipped);
            idle = dcct.chiller(0, 30, 0, tc.cfg);
            tc.verifyEqual(idle.W_chiller_W, 0);
            tc.verifyFalse(idle.lift_clipped);
        end

        function negativeDutyErrors(tc)
            tc.verifyError(@() dcct.chiller(-1, 18, 35, tc.cfg), 'dcct:chiller:badInput');
        end
    end
end
