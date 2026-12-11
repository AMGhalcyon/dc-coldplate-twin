classdef TestCompare < matlab.unittest.TestCase
    % Scaled output comparison for V9 / V6 (decisions.md D20 item 15). Mirrors tests/test_compare.py.

    properties (Constant)
        REF = struct('P_total_W', 1e5, 'W_chiller_W', 10.0, 'W_fan_W', 0.0, ...
            'T_coil_out_C', 0.0, 'V_tcs_lpm', 180.0, 's_fan', 0.0)
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
        end
    end

    methods
        function s = with(tc, key, value)
            s = tc.REF;
            s.(key) = value;
        end
    end

    methods (Test)
        function scalesByKind(tc)
            tc.verifyEqual(dcct.output_scale('W_chiller_W', tc.REF), 1e5);
            tc.verifyEqual(dcct.output_scale('T_coil_out_C', tc.REF), 273.15);
            tc.verifyEqual(dcct.output_scale('V_tcs_lpm', tc.REF), 180);
        end

        function powerNearZeroIsJudgedAgainstPTotal(tc)
            t = tc.with('W_chiller_W', 10.0001);
            tc.verifyEqual(dcct.scaled_errors(t, tc.REF, {'W_chiller_W'}).W_chiller_W, 1e-9, ...
                'RelTol', 1e-6);
            tc.verifyEqual(dcct.relative_changes(t, tc.REF, {'W_chiller_W'}).W_chiller_W, 1e-5, ...
                'RelTol', 1e-6);
        end

        function exactZerosAndZeroScale(tc)
            e = dcct.scaled_errors(tc.REF, tc.REF, {'W_fan_W', 's_fan'});
            tc.verifyEqual([e.W_fan_W, e.s_fan], [0, 0]);
            tc.verifyEqual(dcct.scaled_errors(tc.with('s_fan', 1e-12), tc.REF, {'s_fan'}).s_fan, Inf);
        end

        function temperatureAtZeroCelsiusUsesKelvin(tc)
            e = dcct.scaled_errors(tc.with('T_coil_out_C', 1e-4), tc.REF, {'T_coil_out_C'});
            tc.verifyEqual(e.T_coil_out_C, 1e-4 / 273.15, 'RelTol', 1e-9);
        end

        function nanHandling(tc)
            a = tc.with('T_coil_out_C', NaN);
            tc.verifyEqual(dcct.scaled_errors(a, a, {'T_coil_out_C'}).T_coil_out_C, 0);
            tc.verifyEqual(dcct.relative_changes(a, a, {'T_coil_out_C'}).T_coil_out_C, 0);
            tc.verifyEqual(dcct.scaled_errors(a, tc.REF, {'T_coil_out_C'}).T_coil_out_C, Inf);
            b = tc.with('T_coil_out_C', 1.0);  % code review L4
            tc.verifyEqual(dcct.relative_changes(a, b, {'T_coil_out_C'}).T_coil_out_C, Inf);
        end
    end
end
