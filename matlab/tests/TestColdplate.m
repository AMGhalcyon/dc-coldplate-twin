classdef TestColdplate < matlab.unittest.TestCase
    % dcct.coldplate: V1 limits and the plate part of the golden case
    % (SPEC §5.2, §8, Appendix A). Mirrors tests/test_coldplate.py.

    properties (Constant)
        REL_TOL = 1e-3            % V1 / V4: within 0.1 %
        LPM_TO_M3S = 1 / 60000
        GOLDEN_Q_W = 1400
        GOLDEN_DT_COOLANT_K = 10.479
        % SPEC Appendix A (properties fixed at 40.0 degC, V = 2.0 L/min, Hausen).
        GOLDEN = struct( ...
            'N_ch', 120, 'D_h_m', 0.54545e-3, 'alpha', 0.1, 'v_ms', 0.30864, ...
            'Re', 125.66, 'Pr', 11.052, 'Gz', 12.626, 'Nu_fd', 6.7879, 'Nu', 7.4809, ...
            'h_Wm2K', 6663.3, 'eta_fin', 0.68181, 'A_eff_m2', 0.031614, ...
            'm_dot_kgs', 0.033664, 'R_conv_KW', 0.0047471, 'R_cal_KW', 0.0074851, ...
            'dp_channels_Pa', 3566.7)
    end

    properties
        plate
        fluid_40C
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            cfg = dcct.load_config();
            tc.plate = cfg.plate;
            tc.fluid_40C = dcct.props('pg25', 40.0);
        end
    end

    methods
        function out = runPlate(tc, V_lpm, plate)
            if nargin < 3
                plate = tc.plate;
            end
            out = dcct.coldplate(plate, tc.fluid_40C, V_lpm * tc.LPM_TO_M3S);
        end
    end

    methods (Test)
        % --- V1: Shah-London limits (E3) ---
        function v1ParallelPlateLimit(tc)
            [fRe, Nu_fd] = dcct.shah_london(0);
            tc.verifyEqual(fRe, 24, 'RelTol', tc.REL_TOL);
            tc.verifyEqual(Nu_fd, 8.235, 'RelTol', tc.REL_TOL);
        end

        function v1SquareDuctLimit(tc)
            [fRe, Nu_fd] = dcct.shah_london(1);
            tc.verifyEqual(fRe, 14.23, 'RelTol', tc.REL_TOL);
            tc.verifyEqual(Nu_fd, 3.61, 'RelTol', tc.REL_TOL);
        end

        % --- Golden case, plate part (E1-E6, E10) ---
        function goldenPlatePart(tc)
            out = tc.runPlate(2.0);
            keys = fieldnames(tc.GOLDEN);
            for i = 1:numel(keys)
                tc.verifyEqual(out.(keys{i}), tc.GOLDEN.(keys{i}), 'RelTol', tc.REL_TOL, keys{i});
            end
        end

        function goldenCoolantTemperatureRise(tc)
            out = tc.runPlate(2.0);
            tc.verifyEqual(tc.GOLDEN_Q_W * out.R_cal_KW, tc.GOLDEN_DT_COOLANT_K, ...
                'RelTol', tc.REL_TOL);
        end

        function goldenIsLaminar(tc)
            tc.verifyEqual(tc.runPlate(2.0).regime_flag, 'laminar');
        end

        function plateDpIsChannelsPlusPorts(tc)
            out = tc.runPlate(2.0);
            tc.verifyGreaterThan(out.dp_ports_Pa, 0);
            tc.verifyEqual(out.dp_plate_Pa, out.dp_channels_Pa + out.dp_ports_Pa, 'RelTol', 1e-12);
        end

        % --- Model switches and sanity checks ---
        function fullyDevelopedModelDropsHausenTerm(tc)
            p = tc.plate;
            p.nu_model = 'fully_developed';
            out = tc.runPlate(2.0, p);
            tc.verifyEqual(out.Nu, out.Nu_fd);
        end

        function unknownNuModelRaises(tc)
            p = tc.plate;
            p.nu_model = 'dittus_boelter';
            tc.verifyError(@() tc.runPlate(2.0, p), 'dcct:coldplate:badNuModel');
        end

        function laminarChannelDpIsLinearInFlow(tc)
            dp1 = tc.runPlate(1.0).dp_channels_Pa;
            dp2 = tc.runPlate(2.0).dp_channels_Pa;
            tc.verifyEqual(dp2 / dp1, 2, 'RelTol', 1e-12);
        end

        function transitionalReynoldsIsFlagged(tc)
            out = tc.runPlate(40.0);  % Re ~ 2513
            tc.verifyTrue(out.Re > 2000 && out.Re < 3000);
            tc.verifyEqual(out.regime_flag, 'transitional');
        end

        function turbulentReynoldsRaises(tc)
            tc.verifyError(@() tc.runPlate(50.0), 'dcct:coldplate:turbulent');  % Re ~ 3142
        end

        function nonpositiveFlowRaises(tc)
            tc.verifyError(@() dcct.coldplate(tc.plate, tc.fluid_40C, 0), 'dcct:coldplate:badFlow');
        end
    end
end
