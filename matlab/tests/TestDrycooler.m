classdef TestDrycooler < matlab.unittest.TestCase
    % Dry cooler eps-NTU, sizing (Appendix A) and FWS dispatch modes (SPEC §5.6; D20, D22).
    % Mirrors tests/test_drycooler.py.

    properties (Constant)
        M_FWS = 2.488  % kg/s, about 150 L/min of water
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
            tc.sized = dcct.size_drycooler(tc.cfg);
        end
    end

    methods
        function verifyCloses(tc, out, T_in_C, T_set_C)
            load = tc.M_FWS * (dcct.enthalpy('water', T_in_C) - dcct.enthalpy('water', T_set_C));
            tc.verifyEqual(out.Q_dc_W + out.Q_trim_W, load, 'RelTol', 1e-12);
        end
    end

    methods (Test)
        function crToZeroIsOneMinusExp(tc)
            for NTU = [0.1, 1.0, 1.782, 10.0]
                tc.verifyEqual(dcct.eps_crossflow_unmixed(NTU, 1e-12), 1 - exp(-NTU), 'RelTol', 1e-5);
                tc.verifyEqual(dcct.eps_crossflow_unmixed(NTU, 0), 1 - exp(-NTU));
            end
        end

        function epsBadInputErrors(tc)
            for args = {{-0.1, 0.5}, {1.0, 1.5}, {NaN, 0.5}}
                tc.verifyError(@() dcct.eps_crossflow_unmixed(args{1}{:}), ...
                    'dcct:eps_crossflow_unmixed:badInput');
            end
        end

        function sizeReproducesAppendixA(tc)
            s = tc.sized;
            tc.verifyEqual(s.C_air_rated_WK, 12000, 'RelTol', 1e-12);
            tc.verifyEqual(s.C_w_WK, 10404, 'RelTol', 1e-4);
            tc.verifyEqual(s.C_r, 0.867, 'RelTol', 1e-3);
            tc.verifyEqual(s.eps, 0.622, 'RelTol', 1e-3);
            tc.verifyEqual(s.NTU, 1.782, 'RelTol', 1e-3);
            tc.verifyEqual(round(s.UA_rated_WK / 100) / 10, 18.5);
            tc.verifyEqual(s.T_w_in_C, 43.53, 'RelTol', 1e-3);
            tc.verifyEqual(s.W_fan_rated_W, 3000, 'RelTol', 1e-12);
        end

        function ratedPointReturnsDesignDuty(tc)
            s = tc.sized;
            out = dcct.drycooler(1.0, s.T_w_in_C, s.T_air_in_C, s.C_w_WK, s, tc.cfg);
            tc.verifyEqual(out.Q_W, 120000, 'RelTol', 1e-9);
            tc.verifyEqual(out.W_fan_W, s.W_fan_rated_W);
        end

        function fanLaws(tc)
            s = tc.sized;
            out = dcct.drycooler(0.5, 40.0, 20.0, 1e4, s, tc.cfg);
            tc.verifyEqual(out.UA_WK, s.UA_rated_WK * 0.5^0.6, 'RelTol', 1e-14);
            tc.verifyEqual(out.C_air_WK, s.C_air_rated_WK * 0.5, 'RelTol', 1e-14);
            tc.verifyEqual(out.W_fan_W, s.W_fan_rated_W * 0.125, 'RelTol', 1e-14);
        end

        function freeModeFindsMinimumFanSpeed(tc)
            out = dcct.dispatch_fws(40.0, 30.0, 15.0, tc.M_FWS, tc.sized, tc.cfg);
            tc.verifyEqual(out.mode, 'free');
            tc.verifyEqual([out.Q_trim_W, out.bypass_frac], [0, 1]);
            tc.verifyTrue(out.s_fan > 0.1 && out.s_fan < 1.0);
            tc.verifyEqual([out.T_dc_out_C, out.T_coil_out_C], [30, 30]);
            tc.verifyCloses(out, 40.0, 30.0);
            C_w = tc.M_FWS * dcct.cp_mean('water', 30.0, 40.0);
            tc.verifyLessThan(dcct.drycooler(out.s_fan * 0.99, 40.0, 15.0, C_w, tc.sized, ...
                tc.cfg).Q_W, out.Q_dc_W);
        end

        function partialModeFullFanPlusTrim(tc)
            out = dcct.dispatch_fws(40.0, 30.0, 32.0, tc.M_FWS, tc.sized, tc.cfg);
            tc.verifyEqual(out.mode, 'partial');
            tc.verifyEqual(out.s_fan, 1.0);
            tc.verifyTrue(out.T_dc_out_C > 30 && out.T_dc_out_C < 40 && out.Q_trim_W > 0);
            tc.verifyCloses(out, 40.0, 30.0);
            C_w = tc.M_FWS * (dcct.enthalpy('water', 40.0) - dcct.enthalpy('water', out.T_dc_out_C)) ...
                / (40.0 - out.T_dc_out_C);
            tc.verifyEqual(dcct.drycooler(1.0, 40.0, 32.0, C_w, tc.sized, tc.cfg).Q_W, ...
                out.Q_dc_W, 'RelTol', 1e-9);
        end

        function chillerModeWhenAmbientHotterThanInlet(tc)
            out = dcct.dispatch_fws(40.0, 30.0, 40.0, tc.M_FWS, tc.sized, tc.cfg);
            tc.verifyEqual(out.mode, 'chiller');
            tc.verifyEqual([out.s_fan, out.W_fan_W, out.Q_dc_W], [0, 0, 0]);
            tc.verifyTrue(isnan(out.T_coil_out_C));
            tc.verifyFalse(out.coil_freeze_risk);
            tc.verifyCloses(out, 40.0, 30.0);
        end

        function d22ChillerOnlyWhenCheaperThanFullFanPlusTrim(tc)
            out = dcct.dispatch_fws(40.0, 30.0, 39.5, tc.M_FWS, tc.sized, tc.cfg);
            tc.verifyEqual(out.mode, 'chiller');
            tc.verifyEqual([out.W_fan_W, out.Q_dc_W], [0, 0]);
            tc.verifyCloses(out, 40.0, 30.0);
        end

        function d22CoolingPowerIsContinuousAcrossTheSwitch(tc)
            d = @(T_amb) dcct.dispatch_fws(40.0, 30.0, T_amb, tc.M_FWS, tc.sized, tc.cfg);
            P = @(o, T_amb) o.W_fan_W + dcct.chiller(o.Q_trim_W, 30.0, T_amb, tc.cfg).W_chiller_W;
            lo = 32.0;
            hi = 39.5;
            tc.verifyEqual(d(lo).mode, 'partial');
            for i = 1:50
                mid = (lo + hi) / 2;
                if strcmp(d(mid).mode, 'partial')
                    lo = mid;
                else
                    hi = mid;
                end
            end
            a = d(lo);
            b = d(hi);
            tc.verifyEqual({a.mode, b.mode}, {'partial', 'chiller'});
            tc.verifyGreaterThan(a.W_fan_W, 0);
            tc.verifyEqual(P(a, lo), P(b, hi), 'AbsTol', 1e-6);
        end

        function bypassAtMinimumFanHoldsSetpoint(tc)
            out = dcct.dispatch_fws(31.0, 30.0, 5.0, tc.M_FWS, tc.sized, tc.cfg);
            tc.verifyEqual(out.mode, 'free');
            tc.verifyEqual(out.s_fan, 0.1);
            tc.verifyTrue(out.bypass_frac > 0 && out.bypass_frac < 1);
            tc.verifyEqual(out.T_dc_out_C, 30.0);
            tc.verifyLessThan(out.T_coil_out_C, 30.0);
            tc.verifyFalse(out.coil_freeze_risk);
            tc.verifyCloses(out, 31.0, 30.0);
        end

        function freezeRiskIsFlaggedNotRaised(tc)
            out = dcct.dispatch_fws(30.5, 30.0, -10.0, tc.M_FWS, tc.sized, tc.cfg);
            tc.verifyLessThan(out.bypass_frac, 0.1);
            tc.verifyLessThanOrEqual(out.T_coil_out_C, 0);
            tc.verifyTrue(out.coil_freeze_risk);
        end

        function badInputsError(tc)
            for args = {{30.0, tc.M_FWS}, {29.0, tc.M_FWS}, {40.0, 0}}
                tc.verifyError(@() dcct.dispatch_fws(args{1}{1}, 30.0, 15.0, args{1}{2}, ...
                    tc.sized, tc.cfg), 'dcct:dispatch_fws:badInput');
            end
            tc.verifyError(@() dcct.drycooler(0, 40, 20, 1e4, tc.sized, tc.cfg), ...
                'dcct:drycooler:badInput');
        end

        function sizeUnreachableEpsErrors(tc)
            c = tc.cfg;
            c.drycooler.NTU_max = 0.5;
            tc.verifyError(@() dcct.size_drycooler(c), 'dcct:size_drycooler:unreachable');
        end

        function brentNoConvergenceErrors(tc)
            c = tc.cfg;
            c.drycooler.max_iter = 1;
            tc.verifyError(@() dcct.dispatch_fws(40.0, 30.0, 15.0, tc.M_FWS, tc.sized, c), ...
                'dcct:dispatch_fws:noConvergence');
        end
    end
end
