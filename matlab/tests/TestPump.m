classdef TestPump < matlab.unittest.TestCase
    % Pump (SPEC §5.4): sizing from the design point, efficiency, operating point, V8.
    % Mirrors tests/test_pump.py.

    properties (Constant)
        FLOW_REL_TOL = 1e-9
        SPEEDS = 0.3:0.1:1.0
        V8_REL_TOL = 5e-3  % SPEC §8 V8 criterion (0.5 %)
    end

    properties
        cfg
        fluids
        sized
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            tc.cfg = dcct.load_config();
            p = dcct.props('pg25', 40.0);
            tc.fluids.sup = p;
            tc.fluids.tcs = p;
            tc.fluids.gpu = [p, p];
            tc.fluids.cpu = [p, p];
            tc.sized = dcct.size_pump(tc.cfg, tc.fluids);
        end
    end

    methods (Test)
        function sizePumpDesignPoint(tc)
            s = tc.sized;
            tc.verifyEqual(s.Q_design_W, 120000);
            tc.verifyEqual(s.V_design_m3s, dcct.lpm_to_m3s(240), 'RelTol', 1e-14);
            dp_design = dcct.system_dp(s.V_design_m3s, tc.cfg, tc.fluids).dp_total_Pa;
            tc.verifyEqual(s.dp_design_Pa, dp_design);
            tc.verifyEqual(dcct.pump(0, 1, s, tc.cfg.pump).dp_pump_Pa, ...
                tc.cfg.pump.shutoff_ratio * dp_design, 'RelTol', 1e-14);
            tc.verifyEqual(dcct.pump(s.V_design_m3s, 1, s, tc.cfg.pump).dp_pump_Pa, dp_design, ...
                'RelTol', 1e-12);
        end

        function fullSpeedOperatingPointIsDesignFlow(tc)
            op = dcct.pump_operating_point(1.0, tc.sized, tc.cfg, tc.fluids);
            tc.verifyEqual(op.V_tcs_m3s, tc.sized.V_design_m3s, 'RelTol', tc.FLOW_REL_TOL);
            tc.verifyEqual(op.eta_pump, tc.cfg.pump.eta_max, 'RelTol', 1e-9);
        end

        function operatingPointBalancesAndRisesWithSpeed(tc)
            flows = zeros(size(tc.SPEEDS));
            for i = 1:numel(tc.SPEEDS)
                op = dcct.pump_operating_point(tc.SPEEDS(i), tc.sized, tc.cfg, tc.fluids);
                tc.verifyLessThan(op.residual_Pa, 1e-6);
                tc.verifyEqual(op.dp_pump_Pa, op.dp_total_Pa, 'RelTol', 1e-9);
                tc.verifyGreaterThan(op.V_tcs_m3s, 0);
                tc.verifyLessThan(op.V_tcs_m3s, op.V_upper_m3s);
                flows(i) = op.V_tcs_m3s;
            end
            tc.verifyTrue(all(diff(flows) > 0));
        end

        function efficiencyPeakAndClip(tc)
            pc = tc.cfg.pump;
            s = tc.sized;
            for sp = [0.4, 1.0]
                tc.verifyEqual(dcct.pump(sp * s.V_BEP_m3s, sp, s, pc).eta_pump, pc.eta_max);
            end
            tc.verifyEqual(dcct.pump(0, 1, s, pc).eta_pump, pc.eta_min);
            out = dcct.pump(s.V_BEP_m3s, 1, s, pc);
            tc.verifyEqual(out.W_pump_W, ...
                s.V_BEP_m3s * out.dp_pump_Pa / (pc.eta_max * pc.eta_motor_vfd), 'RelTol', 1e-14);
        end

        function badInputRaises(tc)
            pc = tc.cfg.pump;
            tc.verifyError(@() dcct.pump(1e-3, 0, tc.sized, pc), 'dcct:pump:badInput');
            tc.verifyError(@() dcct.pump(1e-3, -0.5, tc.sized, pc), 'dcct:pump:badInput');
            tc.verifyError(@() dcct.pump(-1e-3, 1, tc.sized, pc), 'dcct:pump:badInput');
            for s = [0, Inf, NaN]
                tc.verifyError(@() dcct.pump_operating_point(s, tc.sized, tc.cfg, tc.fluids), ...
                    'dcct:pump_operating_point:badInput');
            end
            for ratio = [1.0, 0.9]
                c = tc.cfg;
                c.pump.shutoff_ratio = ratio;
                tc.verifyError(@() dcct.size_pump(c, tc.fluids), 'dcct:size_pump:badInput');
            end
        end

        function goldenSizingAndOperatingPoints(tc)
            % D15 / physics.md §5.4 numbers, reproduced independently (hand calc and review B).
            tc.verifyEqual(tc.sized.a0_Pa, 200095.4, 'RelTol', 1e-6);
            tc.verifyEqual(tc.sized.a2_Pas2m6, 2.88599e9, 'RelTol', 1e-5);
            op = dcct.pump_operating_point(0.3, tc.sized, tc.cfg, tc.fluids);
            tc.verifyEqual(op.V_tcs_m3s * 60000, 66.653, 'RelTol', 1e-5);
            c2 = tc.cfg;
            c2.gpus_in_series = 2;
            op2 = dcct.pump_operating_point(1.0, tc.sized, c2, tc.fluids);
            tc.verifyEqual(op2.V_tcs_m3s * 60000, 224.239, 'RelTol', 1e-5);
        end

        function hotFullSpeedDoesNotTripTurbulenceGuard(tc)
            % D15 tight bracket: at 80 degC a wide [0, run-out] bracket sends Re > 3000 through
            % the CPU branch at trial points; the plate-free upper end keeps trial flows laminar.
            hot = dcct.props('pg25', 80.0);
            fl = struct('sup', hot, 'tcs', hot, 'gpu', [hot, hot], 'cpu', [hot, hot]);
            for n_ser = [1, 2]
                c = tc.cfg;
                c.gpus_in_series = n_ser;
                op = dcct.pump_operating_point(1.0, tc.sized, c, fl);
                tc.verifyLessThan(op.residual_Pa, 1e-6);
            end
        end

        function operatingPointEndpointErrorKeepsIdentifier(tc)
            % Errors at a bracket endpoint must not be wrapped by fzero (review B, LOW-2).
            c = tc.cfg;
            c.plate.Re_turbulent_min = 1;
            tc.verifyError(@() dcct.pump_operating_point(0.5, tc.sized, c, tc.fluids), ...
                'dcct:coldplate:turbulent');
        end

        function operatingPointNoConvergenceRaises(tc)
            c = tc.cfg;
            c.hydraulics.max_iter = 1;
            tc.verifyError(@() dcct.pump_operating_point(0.5, tc.sized, c, tc.fluids), ...
                'dcct:pump_operating_point:noConvergence');
        end

        function v8AffinityPowerScalesWithSpeedCubed(tc)
            % V8: pure-quadratic system (quadratic plates, CDU HX n = 2) => W proportional to s^3.
            c = tc.cfg;
            c.hydraulics.plate_dp_model = 'quadratic';
            c.hydraulics.cdu_hx_tcs.n = 2;
            pp = dcct.size_pump(c, tc.fluids);
            W_full = dcct.pump_operating_point(1.0, pp, c, tc.fluids).W_pump_W;
            for s = tc.SPEEDS
                W = dcct.pump_operating_point(s, pp, c, tc.fluids).W_pump_W;
                tc.verifyEqual(W / W_full, s^3, 'RelTol', tc.V8_REL_TOL);
                tc.verifyEqual(W / W_full, s^3, 'RelTol', 1e-8);  % exact up to solver tolerance
            end
        end

        function physicalSystemBreaksAffinity(tc)
            % Laminar plates make the system curve partly linear in V, so V(s) is not prop. to s.
            op = dcct.pump_operating_point(0.3, tc.sized, tc.cfg, tc.fluids);
            tc.verifyLessThan(op.V_tcs_m3s, 0.3 * tc.sized.V_design_m3s);
        end
    end
end
