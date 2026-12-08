classdef TestFwsPump < matlab.unittest.TestCase
    % FWS pump (SPEC §5.4; decisions.md D17): sizing at 180 L/min, V8-style affinity check, C7.
    % Mirrors tests/test_fws_pump.py.

    properties (Constant)
        V_FWS_FRACS = round(0.4:0.1:1.2, 10)  % SPEC §9 range of V_fws_frac
        S_FWS_MIN = 0.3  % SPEC §5.8 C7 (owner, D17)
        S_FWS_MAX = 1.0
    end

    properties
        cfg
        sized
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            tc.cfg = dcct.load_config();
            tc.sized = dcct.size_fws_pump(tc.cfg);
        end
    end

    methods
        function op = fracOp(tc, frac)
            op = dcct.fws_operating_point(frac * dcct.lpm_to_m3s(tc.cfg.v_fws_design_lpm), ...
                tc.sized, tc.cfg);
        end
    end

    methods (Test)
        function systemCurvePassesThroughDesignPoint(tc)
            V_ref = dcct.lpm_to_m3s(tc.cfg.v_fws_design_lpm);
            tc.verifyEqual(dcct.fws_system_dp(V_ref, tc.cfg), 150000, 'RelTol', 1e-14);
            tc.verifyEqual(dcct.fws_system_dp(0, tc.cfg), 0);
        end

        function sizeFwsPumpSizingPoint(tc)
            s = tc.sized;
            V_sp = dcct.lpm_to_m3s(180);
            tc.verifyEqual(s.V_design_m3s, V_sp, 'RelTol', 1e-14);
            tc.verifyEqual(s.V_BEP_m3s, V_sp, 'RelTol', 1e-14);
            tc.verifyEqual(s.dp_design_Pa, 216000, 'RelTol', 1e-12);
            tc.verifyEqual(s.a0_Pa, 280800, 'RelTol', 1e-12);
            tc.verifyEqual(dcct.pump(V_sp, 1, s, tc.cfg.pump).dp_pump_Pa, 216000, 'RelTol', 1e-12);
            runout_lpm = sqrt(s.a0_Pa / s.a2_Pas2m6) / dcct.lpm_to_m3s(1);
            tc.verifyEqual(runout_lpm, 180 * sqrt(13 / 3), 'RelTol', 1e-12);
            tc.verifyEqual(runout_lpm, 374.7, 'RelTol', 1e-4);
        end

        function sizeFwsPumpLogsCoefficients(tc)
            txt = evalc('dcct.size_fws_pump(tc.cfg);');
            tc.verifySubstring(txt, 'size_fws_pump: a0 =');
            tc.verifySubstring(txt, 'a2 =');
        end

        function powerScalesWithFlowFractionCubed(tc)
            % V8-style (owner request): pure-quadratic system => s_fws = V_fws_frac/1.2,
            % eta = eta_max, W proportional to frac^3.
            W_ref = tc.fracOp(1.0).W_pump_W;
            pc = tc.cfg.pump;
            tc.verifyEqual(W_ref, 0.0025 * 150000 / (pc.eta_max * pc.eta_motor_vfd), ...
                'RelTol', 1e-12);
            tc.verifyEqual(W_ref, 721.15, 'AbsTol', 0.01);  % eta_mot = 0.80 (D18)
            tc.verifyEqual(tc.fracOp(1.2).W_pump_W, 1246.15, 'AbsTol', 0.01);
            for frac = tc.V_FWS_FRACS
                op = tc.fracOp(frac);
                tc.verifyEqual(op.eta_pump, tc.cfg.pump.eta_max, 'RelTol', 1e-12);
                tc.verifyEqual(op.s_fws, frac / 1.2, 'RelTol', 1e-14);
                tc.verifyEqual(op.W_pump_W / W_ref, frac^3, 'RelTol', 1e-12);
                tc.verifyEqual(op.dp_pump_Pa, op.dp_sys_Pa, 'RelTol', 1e-12);
                tc.verifyEqual(op.dp_sys_Pa, tc.cfg.fws_pump.dp_sys_design_Pa * frac^2, ...
                    'RelTol', 1e-12);
            end
        end

        function c7SpeedRangeOverSampledFlows(tc)
            speeds = arrayfun(@(f) tc.fracOp(f).s_fws, tc.V_FWS_FRACS);
            tc.verifyEqual(min(speeds), 1 / 3, 'RelTol', 1e-14);
            tc.verifyEqual(max(speeds), 1, 'RelTol', 1e-14);
            tc.verifyGreaterThanOrEqual(min(speeds), tc.S_FWS_MIN);
            tc.verifyLessThanOrEqual(max(speeds), tc.S_FWS_MAX);
        end

        function outsideC7IsNotAnError(tc)
            % C7 is a flag (Day 5), not an exception.
            tc.verifyEqual(tc.fracOp(1.5).s_fws, 1.25, 'RelTol', 1e-14);
        end

        function badFlowRaises(tc)
            for V = [0, -1e-3, NaN, Inf]
                tc.verifyError(@() dcct.fws_operating_point(V, tc.sized, tc.cfg), ...
                    'dcct:fws_operating_point:badInput');
            end
            for V = [-1e-3, NaN]
                tc.verifyError(@() dcct.fws_system_dp(V, tc.cfg), 'dcct:fws_system_dp:badInput');
            end
        end
    end
end
