"""Run a MATLAB function through the MATLAB Engine API for Python (SPEC §0.4, §9, §14).

The engine is installed by the owner from ``<matlabroot>/extern/engines/python``; it is not a
pip dependency of this package, so it is imported only when a function is run.
"""

from dcct.physics.config import REPO_ROOT

MATLAB_PATHS = (REPO_ROOT / "matlab", REPO_ROOT / "matlab" / "scripts")


def run_matlab(function: str, *args: str) -> None:
    """Start MATLAB, call ``function(*args)`` with no outputs, and always quit.

    Args:
        function: MATLAB function on ``MATLAB_PATHS`` [-].
        args: its string arguments [-].

    Raises:
        RuntimeError: ``matlab.engine`` cannot be imported. MATLAB errors propagate.
    """
    try:
        import matlab.engine
    except ImportError as err:
        raise RuntimeError("matlab.engine is not importable: install the MATLAB Engine in this "
                           "environment (SPEC §0.4, owner-only)") from err
    eng = matlab.engine.start_matlab()
    try:
        eng.addpath(*map(str, MATLAB_PATHS), nargout=0)
        getattr(eng, function)(*args, nargout=0)
    finally:
        eng.quit()
