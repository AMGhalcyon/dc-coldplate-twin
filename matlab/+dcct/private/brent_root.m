function [x, iterations] = brent_root(f, lo, hi, xtol, max_iter, who)
%BRENT_ROOT Bracketed Brent root (fzero) of f on [lo, hi] to an absolute xtol (D14).
%   fzero's error is <= 4*TolX*max(|x|,1); TolX is scaled so that this is <= xtol, as scipy's
%   brentq xtol in the Python twin (dcct.physics.drycooler._brent). The endpoints are evaluated
%   first: fzero would wrap their errors and drop the identifier (as pump_operating_point.m).
%   Errors: dcct:<who>:noConvergence.
    TolX = max(xtol / (4 * max([abs(lo), abs(hi), 1])), eps);
    f(lo);
    f(hi);
    [x, ~, exitflag, info] = fzero(f, [lo, hi], optimset('TolX', TolX));
    iterations = info.iterations;
    if exitflag ~= 1 || iterations > max_iter
        error(['dcct:' who ':noConvergence'], ...
            '%s: Brent did not converge on [%g, %g] (exitflag %d, %d iterations)', ...
            who, lo, hi, exitflag, iterations);
    end
end
