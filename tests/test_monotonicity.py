"""V7 (SPEC §8): T_j_max rises with u, T_fws_set and R''_TIM and falls with V_fws_frac, and the
rise T_j_max − T_tcs_sup falls with s_tcs, as property-based tests over the SPEC §9 ranges
(decisions.md D23). MATLAB twin: ``matlab/tests/TestMonotonicity.m`` (fixed pairs).

T_j_max itself is not monotone in s_tcs: with a water-side-limited CDU the return temperature
is pinned, and more TCS flow then warms the supply (D23).

Each example is an ordered pair (cool point, hot point) differing in one input. T_j does not
depend on T_amb, s_fan or the cooling mode (the FWS side does not feed back, D20).

Failure rule (D23): a runaway or out-of-property-range hot point passes (T_j → ∞ there); the
same on the cool point alone fails; both failing gives no information. Other errors fail.
"""

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.leakage import ThermalRunawayError
from dcct.physics.props import PropertyRangeError
from dcct.physics.solve_rack import solve_rack

CFG = load_config()
BOUNDS = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
# Direction of the checked temperature with each input (+1 rises, −1 falls).
DIRECTIONS = {"u": 1, "T_fws_set": 1, "R_tim_Kcm2W": 1, "s_tcs": -1, "V_fws_frac": -1}
# s_tcs is checked on the rise above the TCS supply, every other input on T_j_max (D23).
REFERENCE = {"s_tcs": "T_tcs_sup"}
MIN_STEP = 0.01  # smallest step between the two points, as a share of the input's range
# Two independent solves, each within about tol_K of its true T_j (validation.md V7).
TOL_K = 2 * CFG["solver"]["tol_K"]


@st.composite
def pairs(draw, name):
    """A base operating point and two values a < b of ``name``, at least MIN_STEP apart."""
    base = {k: draw(st.floats(b["min"], b["max"])) for k, b in BOUNDS.items() if "min" in b}
    base["gpus_in_series"] = draw(st.sampled_from(BOUNDS["gpus_in_series"]["values"]))
    lo, hi = BOUNDS[name]["min"], BOUNDS[name]["max"]
    step = MIN_STEP * (hi - lo)
    a = draw(st.floats(lo, hi - step))
    b = draw(st.floats(min(a + step, hi), hi))
    return base, a, b


def temperature(inputs: dict, name: str) -> float | None:
    """T_j_max [°C], or for ``name`` in ``REFERENCE`` its rise above that temperature [K].

    None when there is no steady state inside the property table.
    """
    try:
        out = solve_rack(inputs, CFG)
    except (ThermalRunawayError, PropertyRangeError):
        return None
    return out["T_j_max"] - (out[REFERENCE[name]] if name in REFERENCE else 0.0)


@pytest.mark.parametrize("name", DIRECTIONS)
@pytest.mark.parametrize("examples", [25, pytest.param(300, marks=pytest.mark.slow)])
def test_v7_junction_temperature_is_monotonic(name, examples):
    @settings(max_examples=examples, derandomize=True, deadline=None)
    @given(pairs(name))
    def check(case):
        base, a, b = case
        cool, hot = (a, b) if DIRECTIONS[name] > 0 else (b, a)
        T_cool = temperature(base | {name: cool}, name)
        T_hot = temperature(base | {name: hot}, name)
        where = f"{name}: cool {cool!r} -> {T_cool}, hot {hot!r} -> {T_hot}, base {base}"
        if T_cool is None:
            assume(T_hot is not None)
            pytest.fail(f"the cooler point has no steady state but the hotter one does; {where}")
        if T_hot is not None:
            assert T_hot - T_cool >= -TOL_K, f"dT_j = {T_hot - T_cool:.3e} K; {where}"

    check()
