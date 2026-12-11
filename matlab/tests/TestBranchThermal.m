classdef TestBranchThermal < matlab.unittest.TestCase
    % dcct.branch_thermal (E9 series rule, §5.3): series plates, energy balance, CPU, runaway.
    % Mirrors tests/test_branch_thermal.py.

    properties (Constant)
        V_2LPM = 2.0 / 60000
    end

    properties
        cfg
        p
        fl
    end

    methods (TestClassSetup)
        function setup(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
            tc.cfg = dcct.load_config();
            tc.p = dcct.props('pg25', 40.0);
            tc.fl = [tc.p, tc.p];
        end
    end

    methods (Test)
        function singleGpuPlateEqualsLeakage(tc)
            out = dcct.branch_thermal(35, tc.V_2LPM, 1, 'gpu', 1, tc.cfg, tc.fl);
            R = dcct.plate_thermal(tc.cfg.plate, tc.p, tc.V_2LPM).R_total_KW;
            lk = dcct.leakage(35, R, 1, tc.cfg.gpu_tdp_W, tc.cfg.leakage);
            tc.verifyEqual(out.T_j_C, lk.T_j_C);
            tc.verifyEqual(out.Q_W, lk.P_gpu_W);
            tc.verifyEqual(out.T_j_C, 85.29, 'RelTol', 1e-3);  % Appendix A leakage point
        end

        function seriesGpuPlatesSeePreheatedCoolant(tc)
            out = dcct.branch_thermal(35, tc.V_2LPM, 2, 'gpu', 1, tc.cfg, tc.fl);
            tc.verifyEqual(out.T_in_C(2), out.T_out_C(1));
            tc.verifyGreaterThan(out.T_j_C(2), out.T_j_C(1));
            tc.verifyGreaterThan(out.Q_W(2), out.Q_W(1));  % hotter junction, more leakage
            tc.verifyEqual(out.T_out_branch_C, out.T_out_C(2));
            % Equal properties: the mass-flow rescaling V*(rho_1/rho_2) is exactly V.
            R = dcct.plate_thermal(tc.cfg.plate, tc.p, tc.V_2LPM).R_total_KW;
            lk = dcct.leakage(out.T_in_C(2), R, 1, tc.cfg.gpu_tdp_W, tc.cfg.leakage);
            tc.verifyEqual(out.Q_W(2), lk.P_gpu_W);
        end

        function branchEnergyBalance(tc)
            % Enthalpy balance (D20): sum(Q) = m_dot*(h(T_out) - h(T_in)), to round-off.
            m_dot_kgs = tc.p.rho * tc.V_2LPM;
            for kind = {'gpu', 'cpu'}
                out = dcct.branch_thermal(30, tc.V_2LPM, 2, kind{1}, 0.7, tc.cfg, tc.fl);
                tc.verifyEqual(out.Q_branch_W, m_dot_kgs * (dcct.enthalpy('pg25', ...
                    out.T_out_branch_C) - dcct.enthalpy('pg25', 30)), 'RelTol', 1e-12);
            end
        end

        function seriesPlatesConserveMassWithMixedFluids(tc)
            % Per-position properties differ (Day 5 lagged update): m_dot = rho_1*V is the same at
            % every plate (D15), and each plate's enthalpy rise is Q_k/m_dot (D20).
            fluids = [dcct.props('pg25', 30.0), dcct.props('pg25', 60.0)];
            m_dot_kgs = fluids(1).rho * tc.V_2LPM;
            for kind = {'gpu', 'cpu'}
                out = dcct.branch_thermal(30, tc.V_2LPM, 2, kind{1}, 0.7, tc.cfg, fluids);
                for k = 1:2
                    dh = dcct.enthalpy('pg25', out.T_out_C(k)) - dcct.enthalpy('pg25', out.T_in_C(k));
                    tc.verifyEqual(out.Q_W(k), m_dot_kgs * dh, 'RelTol', 1e-12);
                end
            end
        end

        function cpuBranchRejectsNonFiniteInput(tc)
            cases = [NaN, 0.5; Inf, 0.5; 30, Inf; 30, NaN];
            for i = 1:size(cases, 1)
                tc.verifyError(@() dcct.branch_thermal(cases(i, 1), tc.V_2LPM, 2, 'cpu', ...
                    cases(i, 2), tc.cfg, tc.fl), 'dcct:branch_thermal:badInput');
            end
        end

        function cpuBranchCaloricRise(tc)
            out = dcct.branch_thermal(30, tc.V_2LPM, 2, 'cpu', 0.5, tc.cfg, tc.fl);
            % The rise follows the table's cp at the actual 30-32 degC, not the fixture's cp at
            % 40 degC (D20); in solve_rack the lagged fluids sit at the plate's own temperatures.
            dh = 2 * 0.5 * tc.cfg.cpu_power_W / (tc.p.rho * tc.V_2LPM);
            tc.verifyEqual(dcct.enthalpy('pg25', out.T_out_branch_C) - dcct.enthalpy('pg25', 30), ...
                dh, 'RelTol', 1e-12);
            tc.verifyTrue(all(isnan([out.T_j_C, out.kappa])));
        end

        function gpuRunawayPropagates(tc)
            % 0.3 L/min, T_in 45 degC, u = 1 runs away (decisions.md D11).
            tc.verifyError(@() dcct.branch_thermal(45, 0.3 / 60000, 1, 'gpu', 1, tc.cfg, ...
                tc.fl), 'dcct:leakage:thermalRunaway');
        end

        function badInputRaises(tc)
            cases = {1, 'fpga', 1; 0, 'gpu', 1; 3, 'gpu', 1; 1, 'cpu', -0.1};
            for i = 1:size(cases, 1)
                tc.verifyError(@() dcct.branch_thermal(30, tc.V_2LPM, cases{i, 1}, ...
                    cases{i, 2}, cases{i, 3}, tc.cfg, tc.fl), 'dcct:branch_thermal:badInput');
            end
        end
    end
end
