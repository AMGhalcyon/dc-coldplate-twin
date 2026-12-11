classdef TestEnthalpy < matlab.unittest.TestCase
    % Enthalpy bookkeeping (decisions.md D20): h(T), its inverse, the cp secant, props_mean.
    % Mirrors tests/test_enthalpy.py.

    properties (TestParameter)
        fluid = {'pg25', 'water'}
    end

    properties (Constant)
        T_SAMPLES_C = [0.0, 0.25, 17.3, 35.0, 40.0, 40.123456789, 61.7, 79.99, 80.0]
    end

    methods (TestClassSetup)
        function addPackageToPath(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
        end
    end

    methods (Test)
        function enthalpyIsExactIntegralOfInterpolatedCp(tc, fluid)
            repo_root = fileparts(fileparts(fileparts(mfilename('fullpath'))));
            t = readmatrix(fullfile(repo_root, 'data', 'properties', [fluid '.csv']), ...
                'NumHeaderLines', 1);
            for T_C = tc.T_SAMPLES_C
                xs = [t(t(:, 1) < T_C, 1); T_C];
                ref = 0;  % T_C at the first node: empty integral (trapz needs >= 2 points)
                if numel(xs) > 1
                    ref = trapz(xs, interp1(t(:, 1), t(:, 3), xs));
                end
                tc.verifyEqual(dcct.enthalpy(fluid, T_C), ref, 'RelTol', 1e-12, 'AbsTol', 1e-9);
            end
        end

        function enthalpyDerivativeIsCp(tc, fluid)
            T_C = 42.3;
            d = 1e-4;
            slope = (dcct.enthalpy(fluid, T_C + d) - dcct.enthalpy(fluid, T_C - d)) / (2 * d);
            tc.verifyEqual(slope, dcct.props(fluid, T_C).cp, 'RelTol', 1e-8);
        end

        function inverseRoundTrip(tc, fluid)
            for T_C = [tc.T_SAMPLES_C, linspace(0, 80, 161)]
                tc.verifyEqual(dcct.enthalpy_inv(fluid, dcct.enthalpy(fluid, T_C)), T_C, ...
                    'AbsTol', 1e-12);
            end
        end

        function enthalpyStrictlyIncreasing(tc, fluid)
            h = arrayfun(@(T) dcct.enthalpy(fluid, T), linspace(0, 80, 1601));
            tc.verifyTrue(all(diff(h) > 0));
        end

        function outOfRangeRaises(tc, fluid)
            h_max = dcct.enthalpy(fluid, 80);
            tc.verifyError(@() dcct.enthalpy(fluid, -0.01), 'dcct:props:outOfRange');
            tc.verifyError(@() dcct.enthalpy(fluid, 80.01), 'dcct:props:outOfRange');
            tc.verifyError(@() dcct.enthalpy_inv(fluid, -1), 'dcct:props:outOfRange');
            tc.verifyError(@() dcct.enthalpy_inv(fluid, h_max + 1), 'dcct:props:outOfRange');
        end

        function propsCpCalIsPointCp(tc)
            p = dcct.props('pg25', 40.0);
            tc.verifyEqual(p.cp_cal, p.cp);
        end

        function cpMeanIsSecantAndSymmetric(tc)
            c = dcct.cp_mean('pg25', 30, 50);
            tc.verifyEqual(c, (dcct.enthalpy('pg25', 50) - dcct.enthalpy('pg25', 30)) / 20, ...
                'RelTol', 1e-14);
            tc.verifyEqual(dcct.cp_mean('pg25', 50, 30), c, 'RelTol', 1e-15);
            tc.verifyEqual(dcct.cp_mean('pg25', 40, 40), dcct.props('pg25', 40).cp);
        end

        function cpMeanKeepsPrecisionOverAFewUlps(tc, fluid)
            % Code review M1 (see tests/test_enthalpy.py): inside an interval, straddling a
            % node and at both table ends, a few-ulp secant equals the point cp.
            for T_C = [33.7, 30.0, 0.0, 80.0]
                point = dcct.props(fluid, T_C).cp;
                for other = [T_C - eps(T_C), T_C + eps(T_C), T_C + 1e-9, T_C - 1e-9]
                    if other >= 0 && other <= 80 && other ~= T_C
                        tc.verifyEqual(dcct.cp_mean(fluid, T_C, other), point, 'RelTol', 1e-10);
                    end
                end
            end
        end

        function cpMeanMatchesEnthalpySecant(tc, fluid)
            for ab = [30.1, 30.4; 29.9, 30.2; 0, 80; 12.3, 47.9]'
                secant = (dcct.enthalpy(fluid, ab(2)) - dcct.enthalpy(fluid, ab(1))) / (ab(2) - ab(1));
                tc.verifyEqual(dcct.cp_mean(fluid, ab(1), ab(2)), secant, 'RelTol', 1e-12);
            end
        end

        function propsMeanUsesMeanTemperatureAndSecant(tc)
            p = dcct.props_mean('pg25', 30, 50);
            mid = dcct.props('pg25', 40);
            tc.verifyEqual([p.rho, p.cp, p.k, p.mu], [mid.rho, mid.cp, mid.k, mid.mu]);
            tc.verifyEqual(p.cp_cal, dcct.cp_mean('pg25', 30, 50));
        end

        function plateRisesSumToCduDuty(tc)
            % Owner's D20 check: a 20 K loop rise at 30-60 degC split over unequal plate heats.
            m_dot_kgs = 0.75;
            for T_in_C = [30, 40]
                Q_W = [0.31, 0.17, 0.22, 0.30] * m_dot_kgs ...
                    * dcct.cp_mean('pg25', T_in_C, T_in_C + 20) * 20;
                T_C = T_in_C;
                for q = Q_W
                    T_C = dcct.enthalpy_inv('pg25', dcct.enthalpy('pg25', T_C) + q / m_dot_kgs);
                end
                duty_W = m_dot_kgs * dcct.cp_mean('pg25', T_in_C, T_C) * (T_C - T_in_C);
                tc.verifyEqual(T_C, T_in_C + 20, 'AbsTol', 1e-9);
                tc.verifyEqual(duty_W, sum(Q_W), 'RelTol', 1e-12);
            end
        end
    end
end
