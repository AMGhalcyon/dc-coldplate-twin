classdef TestProps < matlab.unittest.TestCase
    % dcct.props: linear interpolation of the committed CoolProp tables (SPEC §5.1).
    % Mirrors tests/test_props.py.

    methods (TestClassSetup)
        function addPackageToPath(tc)
            tc.applyFixture(matlab.unittest.fixtures.PathFixture( ...
                fileparts(fileparts(mfilename('fullpath')))));
        end
    end

    methods (Test)
        function gridPointReturnsTableRowExactly(tc)
            repo_root = fileparts(fileparts(fileparts(mfilename('fullpath'))));
            table = readmatrix(fullfile(repo_root, 'data', 'properties', 'pg25.csv'), ...
                'NumHeaderLines', 1);
            row = table(table(:, 1) == 40.0, :);
            p = dcct.props('pg25', 40.0);
            tc.verifyEqual([p.rho, p.cp, p.k, p.mu], row(2:5));
        end

        function midpointIsLinearInterpolation(tc)
            lo = dcct.props('pg25', 40.0);
            hi = dcct.props('pg25', 40.5);
            mid = dcct.props('pg25', 40.25);
            for name = {'rho', 'cp', 'k', 'mu'}
                tc.verifyEqual(mid.(name{1}), 0.5 * (lo.(name{1}) + hi.(name{1})), 'RelTol', 1e-12);
            end
        end

        function outOfRangeRaises(tc)
            tc.verifyError(@() dcct.props('pg25', -0.1), 'dcct:props:outOfRange');
            tc.verifyError(@() dcct.props('pg25', 80.1), 'dcct:props:outOfRange');
        end

        function unknownFluidRaises(tc)
            tc.verifyError(@() dcct.props('glycerol', 40.0), 'dcct:props:noTable');
        end
    end
end
