classdef TestHydraulics < matlab.unittest.TestCase
    % Hydraulics (SPEC §5.4): component power law, plate dp, hand-checkable tray flow splits.
    % Mirrors tests/test_hydraulics.py.

    properties (Constant)
        SPLIT_REL_TOL = 1e-9
        V_TRAY_M3S = 13.0 / 60000
    end

    properties
        cfg
        fluids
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
        end
    end

    methods (Static)
        function A = branchCoeff(c, fluid_list, n, rho_sup)
            % sum_k a_k*rho_sup/rho_k, with a_k = dp/V of a K_plate = 0 plate (exact, linear):
            % branch flows are measured at the tray-inlet density (D15, D20).
            V = dcct.lpm_to_m3s(1.0);
            A = 0;
            for k = 1:n
                a_k = dcct.plate_dp(c.plate, fluid_list(k), V, c.hydraulics) / V;
                A = A + a_k * rho_sup / fluid_list(k).rho;
            end
        end
    end

    methods
        function checkSplit(tc, out, x_expected, y_expected)
            tc.verifyEqual(out.V_gpu_branch_m3s, x_expected, 'RelTol', tc.SPLIT_REL_TOL);
            tc.verifyEqual(out.V_cpu_branch_m3s, y_expected, 'RelTol', tc.SPLIT_REL_TOL);
            total = out.n_gpu_branches * out.V_gpu_branch_m3s + out.V_cpu_branch_m3s;
            tc.verifyEqual(total, tc.V_TRAY_M3S, 'RelTol', 1e-14);
        end
    end

    methods (Test)
        function lpmToM3s(tc)
            tc.verifyEqual(dcct.lpm_to_m3s(60000), 1);
        end

        function componentDpPowerLaw(tc)
            comp = struct('dp_ref_Pa', 40000, 'V_ref_lpm', 180, 'n', 1.8, 'm', 0);
            V_ref = dcct.lpm_to_m3s(180);
            tc.verifyEqual(dcct.component_dp(V_ref, comp, 1e-3, 2e-3, 1000, 1000), 40000, ...
                'RelTol', 1e-14);
            tc.verifyEqual(dcct.component_dp(2 * V_ref, comp, 1e-3, 1e-3, 1000, 1000), ...
                40000 * 2^1.8, 'RelTol', 1e-14);
            tc.verifyEqual(dcct.component_dp(0, comp, 1e-3, 1e-3, 1000, 1000), 0);
            comp.m = 1;
            tc.verifyEqual(dcct.component_dp(V_ref, comp, 2e-3, 1e-3, 1000, 1000), 80000, ...
                'RelTol', 1e-14);
            tc.verifyError(@() dcct.component_dp(-1e-6, comp, 1e-3, 1e-3, 1000, 1000), ...
                'dcct:component_dp:badInput');
        end

        function componentDpDensityFactor(tc)
            % (rho/rho_ref)^(1-m), D19: full power for form losses, none at the laminar limit.
            V_ref = dcct.lpm_to_m3s(180);
            comp = struct('dp_ref_Pa', 40000, 'V_ref_lpm', 180, 'n', 2, 'm', 0);
            tc.verifyEqual(dcct.component_dp(V_ref, comp, 1e-3, 1e-3, 1100, 1000), 44000, ...
                'RelTol', 1e-14);
            comp.n = 1.8; comp.m = 0.2;
            tc.verifyEqual(dcct.component_dp(V_ref, comp, 1e-3, 1e-3, 2000, 1000), ...
                40000 * 2^0.8, 'RelTol', 1e-14);
            comp.n = 1; comp.m = 1;
            tc.verifyEqual(dcct.component_dp(V_ref, comp, 1e-3, 1e-3, 2000, 1000), 40000, ...
                'RelTol', 1e-14);
        end

        function componentExponentsAreDimensionallyConsistent(tc)
            % Fixed geometry: dp = rho*v^2*F(Re), Re ~ V/mu  =>  n + m = 2 (D18).
            for name = {'tray_piping', 'manifolds', 'cdu_hx_tcs', 'filter'}
                comp = tc.cfg.hydraulics.(name{1});
                tc.verifyEqual(comp.n + comp.m, 2, 'AbsTol', 1e-12, name{1});
            end
        end

        function plateDpModels(tc)
            fluid = tc.fluids.tcs;
            plate = tc.cfg.plate;
            hyd = tc.cfg.hydraulics;
            V = dcct.lpm_to_m3s(3.0);
            tc.verifyEqual(dcct.plate_dp(plate, fluid, V, hyd), ...
                dcct.coldplate(plate, fluid, V).dp_plate_Pa);
            tc.verifyEqual(dcct.plate_dp(plate, fluid, 0, hyd), 0);
            quad = hyd;
            quad.plate_dp_model = 'quadratic';
            dp_ref = dcct.coldplate(plate, fluid, dcct.lpm_to_m3s(2.0)).dp_plate_Pa;
            tc.verifyEqual(dcct.plate_dp(plate, fluid, dcct.lpm_to_m3s(2.0), quad), dp_ref, ...
                'RelTol', 1e-14);
            tc.verifyEqual(dcct.plate_dp(plate, fluid, dcct.lpm_to_m3s(4.0), quad), 4 * dp_ref, ...
                'RelTol', 1e-14);
            bad = hyd;
            bad.plate_dp_model = 'cubic';
            tc.verifyError(@() dcct.plate_dp(plate, fluid, V, bad), 'dcct:plate_dp:badModel');
            tc.verifyError(@() dcct.plate_dp(plate, fluid, -V, hyd), 'dcct:plate_dp:badInput');
        end

        function splitLinearPlatesIsHandCheckable(tc)
            % K_plate = 0: laminar channel dp = a*V. 4 GPU branches (1 plate) vs 1 CPU branch of
            % 2 plates: a*x = 2a*y and 4x + y = V  =>  x = V/4.5, y = x/2.
            c = tc.cfg;
            c.plate.K_plate = 0;
            x = tc.V_TRAY_M3S / 4.5;
            tc.checkSplit(dcct.branch_network(tc.V_TRAY_M3S, c, tc.fluids), x, x / 2);
        end

        function splitQuadraticPlatesIsHandCheckable(tc)
            % dp = b*V^2: b*x^2 = 2b*y^2  =>  y = x/sqrt(2), x = V/(4 + 1/sqrt(2)).
            c = tc.cfg;
            c.hydraulics.plate_dp_model = 'quadratic';
            x = tc.V_TRAY_M3S / (4 + 1 / sqrt(2));
            tc.checkSplit(dcct.branch_network(tc.V_TRAY_M3S, c, tc.fluids), x, x / sqrt(2));
        end

        function splitTopology2BranchesAreIdentical(tc)
            % gpus_in_series = 2: two GPU branches and the CPU branch all have 2 identical plates.
            c = tc.cfg;
            c.gpus_in_series = 2;
            out = dcct.branch_network(tc.V_TRAY_M3S, c, tc.fluids);
            tc.verifyEqual(out.n_gpu_branches, 2);
            tc.checkSplit(out, tc.V_TRAY_M3S / 3, tc.V_TRAY_M3S / 3);
        end

        function splitPhysicalHasEqualBranchDp(tc)
            out = dcct.branch_network(tc.V_TRAY_M3S, tc.cfg, tc.fluids);
            dp_cpu = 2 * dcct.plate_dp(tc.cfg.plate, tc.fluids.tcs, out.V_cpu_branch_m3s, ...
                tc.cfg.hydraulics);
            tc.verifyEqual(out.dp_branch_Pa, dp_cpu, 'RelTol', 1e-9);
            tc.verifyLessThan(out.residual_Pa, 1e-6);
            % Mixed law: x/y between sqrt(2) and 2, so x between the quadratic and linear splits.
            tc.verifyGreaterThan(out.V_gpu_branch_m3s, tc.V_TRAY_M3S / (4 + 1 / sqrt(2)));
            tc.verifyLessThan(out.V_gpu_branch_m3s, tc.V_TRAY_M3S / 4.5);
        end

        function splitMixedFluidsIsHandCheckable(tc)
            % Every series position has its own fluid (Day 5 lagged properties); x, y are
            % measured at the tray-inlet density rho_sup, so n_br*x + y = V conserves mass
            % (D20). K_plate = 0, so x*A_gpu = y*A_cpu and n_br*x + y = V
            % =>  x = V/(n_br + A_gpu/A_cpu).
            fl.sup = dcct.props('pg25', 25.0);
            fl.tcs = dcct.props('pg25', 40.0);
            fl.gpu = [dcct.props('pg25', 30.0), dcct.props('pg25', 50.0)];
            fl.cpu = [dcct.props('pg25', 40.0), dcct.props('pg25', 70.0)];
            for n_ser = [1, 2]
                c = tc.cfg;
                c.plate.K_plate = 0;
                c.gpus_in_series = n_ser;
                out = dcct.branch_network(tc.V_TRAY_M3S, c, fl);
                n_br = c.gpus_per_tray / n_ser;
                A_gpu = TestHydraulics.branchCoeff(c, fl.gpu, n_ser, fl.sup.rho);
                A_cpu = TestHydraulics.branchCoeff(c, fl.cpu, c.cpus_per_tray, fl.sup.rho);
                x = tc.V_TRAY_M3S / (n_br + A_gpu / A_cpu);
                tc.checkSplit(out, x, x * A_gpu / A_cpu);
            end
        end

        function rackViscosityRatioUsesLoopFluid(tc)
            c = tc.cfg;
            c.hydraulics.manifolds.m = 1;
            hot = dcct.props('pg25', 60.0);
            ref = dcct.props('pg25', c.hydraulics.T_mu_ref_C);
            fl = struct('sup', hot, 'tcs', hot, 'gpu', [ref, ref], 'cpu', [ref, ref]);
            out = dcct.rack_components_dp(dcct.lpm_to_m3s(240), c, fl);
            tc.verifyEqual(out.dp_manifolds_Pa, 15000 * hot.mu / ref.mu, 'RelTol', 1e-14);
        end

        function rackDensityRatioUsesLoopFluid(tc)
            hot = dcct.props('pg25', 60.0);
            ref = dcct.props('pg25', tc.cfg.hydraulics.T_mu_ref_C);
            fl = struct('sup', hot, 'tcs', hot, 'gpu', [ref, ref], 'cpu', [ref, ref]);
            out = dcct.rack_components_dp(dcct.lpm_to_m3s(240), tc.cfg, fl);
            r = hot.rho / ref.rho;
            hx = tc.cfg.hydraulics.cdu_hx_tcs;
            tc.verifyEqual(out.dp_manifolds_Pa, 15000 * r, 'RelTol', 1e-14);
            tc.verifyEqual(out.dp_cdu_hx_Pa, 40000 * (240 / 180)^hx.n ...
                * (hot.mu / ref.mu)^hx.m * r^(1 - hx.m), 'RelTol', 1e-14);
        end

        function rackComponentsConserveMass(tc)
            % V_tcs is measured at the supply density; each component sees V*rho_sup/rho_tcs (D20).
            sup = dcct.props('pg25', 25.0);
            tcs = dcct.props('pg25', 60.0);
            V = dcct.lpm_to_m3s(240);
            out = dcct.rack_components_dp(V, tc.cfg, struct('sup', sup, 'tcs', tcs));
            same = dcct.rack_components_dp(V * sup.rho / tcs.rho, tc.cfg, ...
                struct('sup', tcs, 'tcs', tcs));
            for name = fieldnames(out)'
                tc.verifyEqual(out.(name{1}), same.(name{1}), 'RelTol', 1e-15);
            end
        end

        function splitShortFluidListRaises(tc)
            fl = tc.fluids;
            fl.cpu = fl.cpu(1);
            tc.verifyError(@() dcct.branch_network(tc.V_TRAY_M3S, tc.cfg, fl), ...
                'dcct:branch_network:badInput');
        end

        function splitEndpointErrorKeepsIdentifier(tc)
            % Errors at a bracket endpoint must not be wrapped by fzero (review B, LOW-2).
            c = tc.cfg;
            c.plate.Re_turbulent_min = 1;  % every flowing plate trips the D8 turbulence guard
            tc.verifyError(@() dcct.branch_network(tc.V_TRAY_M3S, c, tc.fluids), ...
                'dcct:coldplate:turbulent');
        end

        function splitZeroFlow(tc)
            out = dcct.branch_network(0, tc.cfg, tc.fluids);
            tc.verifyEqual([out.V_gpu_branch_m3s, out.V_cpu_branch_m3s, out.dp_branch_Pa], [0, 0, 0]);
        end

        function splitBadInputRaises(tc)
            c = tc.cfg;
            c.gpus_in_series = 3;
            tc.verifyError(@() dcct.branch_network(tc.V_TRAY_M3S, c, tc.fluids), ...
                'dcct:branch_network:badInput');
            c = tc.cfg;
            c.cpus_per_tray = 0;
            tc.verifyError(@() dcct.branch_network(tc.V_TRAY_M3S, c, tc.fluids), ...
                'dcct:branch_network:badInput');
            c = tc.cfg;
            c.gpus_per_tray = 0;
            tc.verifyError(@() dcct.branch_network(tc.V_TRAY_M3S, c, tc.fluids), ...
                'dcct:branch_network:badInput');
            tc.verifyError(@() dcct.branch_network(-tc.V_TRAY_M3S, tc.cfg, tc.fluids), ...
                'dcct:branch_network:badInput');
        end

        function splitNoConvergenceRaises(tc)
            c = tc.cfg;
            c.hydraulics.max_iter = 1;
            tc.verifyError(@() dcct.branch_network(tc.V_TRAY_M3S, c, tc.fluids), ...
                'dcct:branch_network:noConvergence');
        end

        function rackComponentsAtReferenceFlows(tc)
            out = dcct.rack_components_dp(dcct.lpm_to_m3s(180), tc.cfg, tc.fluids);
            tc.verifyEqual(out.dp_cdu_hx_Pa, 40000, 'RelTol', 1e-14);
            tc.verifyEqual(out.dp_filter_Pa, 10000, 'RelTol', 1e-14);
            tray = dcct.rack_components_dp(dcct.lpm_to_m3s(10 * tc.cfg.n_trays), tc.cfg, tc.fluids);
            tc.verifyEqual(tray.dp_tray_piping_Pa, 25000, 'RelTol', 1e-14);
        end

        function systemDpIsSumOfParts(tc)
            out = dcct.system_dp(dcct.lpm_to_m3s(240), tc.cfg, tc.fluids);
            parts = out.dp_manifolds_Pa + out.dp_cdu_hx_Pa + out.dp_filter_Pa ...
                + out.dp_tray_piping_Pa + out.dp_branch_Pa;
            tc.verifyEqual(out.dp_total_Pa, parts, 'RelTol', 1e-14);
            tc.verifyEqual(out.dp_manifolds_Pa, 15000, 'RelTol', 1e-14);
            tc.verifyEqual(dcct.system_dp(0, tc.cfg, tc.fluids).dp_total_Pa, 0);
        end
    end
end
