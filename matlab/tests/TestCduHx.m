classdef TestCduHx < matlab.unittest.TestCase
    % CDU plate HX, counterflow eps-NTU (SPEC §5.5): V3 limits, Appendix A sizing, flow scaling,
    % film-property correction (D21).
    % Mirrors tests/test_cdu_hx.py.

    properties (Constant)
        TOL = 1e-9
        NTUS = [0.1, 1.0, 5.417, 20.0]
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
            tc.sized = dcct.size_cdu(tc.cfg);
        end
    end

    methods
        function [p_t, p_f] = atRef(tc, cp_tcs, cp_fws)
            % Stream props equal to the D21 references (film factors 1) with a chosen caloric cp.
            p_t = tc.sized.props_ref_tcs;
            p_t.cp_cal = cp_tcs;
            p_f = tc.sized.props_ref_fws;
            p_f.cp_cal = cp_fws;
        end
    end

    methods (Test)
        function v3CrToZeroIsOneMinusExp(tc)
            for NTU = tc.NTUS
                tc.verifyEqual(dcct.eps_counterflow(NTU, 1e-12, tc.TOL), 1 - exp(-NTU), ...
                    'RelTol', 1e-5);
            end
        end

        function v3CrOneBranchIsContinuous(tc)
            for NTU = tc.NTUS
                balanced = dcct.eps_counterflow(NTU, 1.0, tc.TOL);
                tc.verifyEqual(balanced, NTU / (1 + NTU));
                tc.verifyEqual(dcct.eps_counterflow(NTU, 0.999999, tc.TOL), balanced, ...
                    'RelTol', 1e-5);
            end
        end

        function epsBadInputRaises(tc)
            cases = [-0.1, 0.5; 1, -0.1; 1, 1.1; NaN, 0.5];
            for i = 1:size(cases, 1)
                tc.verifyError(@() dcct.eps_counterflow(cases(i, 1), cases(i, 2), tc.TOL), ...
                    'dcct:eps_counterflow:badInput');
            end
        end

        function sizeCduReproducesAppendixA(tc)
            s = tc.sized;
            tc.verifyEqual(s.Q_W, 120000);
            tc.verifyEqual(s.C_tcs_WK, 12020, 'RelTol', 1e-3);
            tc.verifyEqual(s.T_tcs_ret_C - s.T_tcs_sup_C, 9.98, 'RelTol', 1e-3);
            tc.verifyEqual(s.C_fws_WK, 10400, 'RelTol', 1e-3);
            tc.verifyEqual(s.C_r, 0.865, 'RelTol', 1e-3);
            tc.verifyEqual(s.eps, 0.8886, 'RelTol', 1e-3);
            tc.verifyEqual(s.NTU, 5.417, 'RelTol', 1e-3);
            tc.verifyEqual(s.UA_ref_WK, 56400, 'RelTol', 1e-3);
            tc.verifyEqual(s.T_fws_ret_C, 43.53, 'RelTol', 1e-3);
        end

        function designPointReturnsDesignDuty(tc)
            s = tc.sized;
            pt = dcct.props('pg25', tc.cfg.cdu.T_props_tcs_C);
            pw = dcct.props('water', tc.cfg.cdu.T_props_fws_C);
            [p_t, p_f] = tc.atRef(pt.cp, pw.cp);
            out = dcct.cdu_hx(s.T_tcs_ret_C, s.T_fws_sup_C, s.m_tcs_ref_kgs, s.m_fws_ref_kgs, ...
                p_t, p_f, s, tc.cfg);
            tc.verifyEqual(out.UA_WK, s.UA_ref_WK, 'RelTol', 1e-14);
            tc.verifyEqual(out.Q_W, 120000, 'RelTol', 1e-12);
        end

        function filmReferencesAreTheDesignStreamMeans(tc)
            tc.verifyEqual(tc.sized.T_ref_tcs_C, 39.99, 'AbsTol', 0.005);
            tc.verifyEqual(tc.sized.T_ref_fws_C, 37.77, 'AbsTol', 0.005);
        end

        function filmFactorIsExactlyOneAtTheReferenceMeans(tc)
            s = tc.sized;
            out = dcct.cdu_hx(s.T_tcs_ret_C, s.T_fws_sup_C, s.m_tcs_ref_kgs, s.m_fws_ref_kgs, ...
                dcct.props_mean('pg25', s.T_tcs_ret_C, s.T_tcs_sup_C), ...
                dcct.props_mean('water', s.T_fws_sup_C, s.T_fws_ret_C), s, tc.cfg);
            tc.verifyEqual([out.film_tcs, out.film_fws], [1, 1]);
            tc.verifyEqual(out.UA_WK, s.UA_ref_WK);
        end

        function designPointKeepsItsApproach(tc)
            s = tc.sized;
            out = dcct.cdu_hx(s.T_tcs_ret_C, s.T_fws_sup_C, s.m_tcs_ref_kgs, s.m_fws_ref_kgs, ...
                dcct.props_mean('pg25', s.T_tcs_ret_C, s.T_tcs_sup_C), ...
                dcct.props_mean('water', s.T_fws_sup_C, s.T_fws_ret_C), s, tc.cfg);
            tc.verifyEqual(out.T_tcs_out_C - s.T_fws_sup_C, 3.0, 'RelTol', 1e-3);
        end

        function filmFactorFullScaling(tc)
            p = dcct.props('water', 20.0);
            r = tc.sized.props_ref_fws;
            expected = (p.mu / r.mu)^(0.7 - 1/3) * (p.cp / r.cp)^(-1/3) * (p.k / r.k)^(-2/3);
            f = dcct.film_factor(p, r, tc.cfg.cdu.UA_flow_exponent, tc.cfg.cdu.Pr_exponent);
            tc.verifyEqual(f, expected, 'RelTol', 1e-14);
            tc.verifyGreaterThan(expected, 1);
        end

        function coldStreamsLowerUaAndWarmRaiseIt(tc)
            s = tc.sized;
            ua = @(T_t, T_f) dcct.cdu_hx(T_t + 5, T_f - 5, s.m_tcs_ref_kgs, s.m_fws_ref_kgs, ...
                dcct.props_mean('pg25', T_t + 5, T_t - 5), ...
                dcct.props_mean('water', T_f - 5, T_f + 5), s, tc.cfg).UA_WK;
            tc.verifyLessThan(ua(25, 20), s.UA_ref_WK);
            tc.verifyGreaterThan(ua(55, 50), s.UA_ref_WK);
        end

        function outletsCloseEnthalpyBalance(tc)
            m_t = 0.9 * tc.sized.m_tcs_ref_kgs;
            m_f = 1.1 * tc.sized.m_fws_ref_kgs;
            [p_t, p_f] = tc.atRef(3990, 4180);
            out = dcct.cdu_hx(50, 30, m_t, m_f, p_t, p_f, tc.sized, tc.cfg);
            tc.verifyEqual(m_t * (dcct.enthalpy('pg25', 50) ...
                - dcct.enthalpy('pg25', out.T_tcs_out_C)), out.Q_W, 'RelTol', 1e-12);
            tc.verifyEqual(m_f * (dcct.enthalpy('water', out.T_fws_out_C) ...
                - dcct.enthalpy('water', 30)), out.Q_W, 'RelTol', 1e-12);
        end

        function uaFlowScalingAndFouling(tc)
            n = tc.cfg.cdu.UA_flow_exponent;
            c = tc.cfg;
            c.cdu.phi_UA = 0.8;
            [p_t, p_f] = tc.atRef(3990, 4180);
            out = dcct.cdu_hx(45, 30, 0.5 * tc.sized.m_tcs_ref_kgs, ...
                1.2 * tc.sized.m_fws_ref_kgs, p_t, p_f, tc.sized, c);
            expected = 0.8 * 2 * tc.sized.UA_ref_WK / (2^n + (1 / 1.2)^n);
            tc.verifyEqual(out.UA_WK, expected, 'RelTol', 1e-14);
        end

        function noDrivingTemperatureNoDuty(tc)
            [p_t, p_f] = tc.atRef(3990, 4180);
            out = dcct.cdu_hx(30, 30, tc.sized.m_tcs_ref_kgs, tc.sized.m_fws_ref_kgs, ...
                p_t, p_f, tc.sized, tc.cfg);
            tc.verifyEqual(out.Q_W, 0);
        end

        function cduBadInputRaises(tc)
            cases = [0, 1; 1, 0; 1, 1.1];
            [p_t, p_f] = tc.atRef(3990, 4180);
            for i = 1:size(cases, 1)
                c = tc.cfg;
                c.cdu.phi_UA = cases(i, 2);
                tc.verifyError(@() dcct.cdu_hx(45, 30, cases(i, 1), 1, p_t, p_f, tc.sized, c), ...
                    'dcct:cdu_hx:badInput');
            end
        end
    end
end
