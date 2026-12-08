classdef TestPlateThermal < matlab.unittest.TestCase
    % dcct.plate_thermal: V4 full golden case (SPEC Appendix A, E1-E10).
    % Mirrors the Appendix A part of tests/test_golden.py (the CoolProp oracle is Python-only).

    properties (Constant)
        REL_TOL = 1e-3
        Q_W = 1400
        T_IN_C = 35
        V_M3S = 2.0 / 60000
        GOLDEN = struct('R_base_KW', 0.011795, 'R_TIM_KW', 0.001875, ...
            'R_plate_KW', 0.024027, 'R_total_KW', 0.035902)
        GOLDEN_T_J_C = 85.263
    end

    properties
        out
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            cfg = dcct.load_config();
            tc.out = dcct.plate_thermal(cfg.plate, dcct.props('pg25', 40.0), tc.V_M3S);
        end
    end

    methods (Test)
        function resistancesMatchAppendixA(tc)
            keys = fieldnames(tc.GOLDEN);
            for i = 1:numel(keys)
                tc.verifyEqual(tc.out.(keys{i}), tc.GOLDEN.(keys{i}), 'RelTol', tc.REL_TOL, keys{i});
            end
        end

        function junctionTemperatureMatchesAppendixA(tc)
            tc.verifyEqual(tc.T_IN_C + tc.Q_W * tc.out.R_total_KW, tc.GOLDEN_T_J_C, ...
                'RelTol', tc.REL_TOL);
        end

        function seriesSumIsConsistent(tc)
            o = tc.out;
            tc.verifyEqual(o.R_total_KW, ...
                o.R_jc_KW + o.R_TIM_KW + o.R_base_KW + o.R_conv_KW + o.R_cal_KW, 'RelTol', 1e-12);
        end
    end
end
