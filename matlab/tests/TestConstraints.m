classdef TestConstraints < matlab.unittest.TestCase
    % Constraint flags C1-C7 and the Magnus dew point (SPEC §5.8). Mirrors tests/test_constraints.py.

    properties
        cfg
        ok
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            tc.cfg = dcct.load_config();
            tc.ok = struct('T_j_max', 85.0, 'T_tcs_sup', 35.0, 'T_tcs_ret', 45.0, ...
                'T_fws_set', 32.0, 'RH_room', 0.5, 'v_manifold_ret_ms', 1.5, 'all_laminar', true, ...
                's_tcs', 0.76, 's_fws', 0.83, 's_fan', 0.5, 'w_class', 'W32');
        end
    end

    methods
        function s = with(tc, key, value)
            s = tc.ok;
            s.(key) = value;
        end
    end

    methods (Test)
        function dewPointMatchesAppendixA(tc)
            tc.verifyEqual(dcct.dew_point(24, 0.5, tc.cfg), 12.93, 'AbsTol', 5e-3);
        end

        function dewPointBadRhErrors(tc)
            for RH = [0, 1.01, NaN]
                tc.verifyError(@() dcct.dew_point(24, RH, tc.cfg), 'dcct:dew_point:badInput');
            end
        end

        function feasibleStateHasNoFlags(tc)
            out = dcct.constraints(tc.ok, tc.cfg);
            tc.verifyFalse(any([out.C1, out.C2, out.C3, out.C4, out.C5, out.C6, out.C7]));
        end

        function eachFlagTripsAtItsLimit(tc)
            cases = {'C1', 'T_j_max', 90.0, 90.001; 'C2', 'T_tcs_sup', 14.94, 14.92; ...
                'C3', 'T_fws_set', 32.0, 32.001; 'C4', 'T_tcs_ret', 65.0, 65.001; ...
                'C5', 'v_manifold_ret_ms', 2.0, 2.001; 'C6', 'all_laminar', true, false; ...
                'C7', 's_tcs', 0.3, 0.299; 'C7', 's_fws', 1.0, 1.001; 'C7', 's_fan', 0.1, 0.099};
            for i = 1:size(cases, 1)
                [flag, key, good, bad] = cases{i, :};
                tc.verifyFalse(dcct.constraints(tc.with(key, good), tc.cfg).(flag), key);
                tc.verifyTrue(dcct.constraints(tc.with(key, bad), tc.cfg).(flag), key);
            end
        end

        function fansOffIsNotC7(tc)
            tc.verifyFalse(dcct.constraints(tc.with('s_fan', 0), tc.cfg).C7);
        end

        function wClassSelectsTheLimit(tc)
            s = tc.with('T_fws_set', 40.0);
            s.w_class = 'W40';
            tc.verifyFalse(dcct.constraints(s, tc.cfg).C3);
            tc.verifyError(@() dcct.constraints(tc.with('w_class', 'W99'), tc.cfg), ...
                'dcct:constraints:badWClass');
        end
    end
end
