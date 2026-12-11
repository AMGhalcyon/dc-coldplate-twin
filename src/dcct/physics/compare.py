"""Scaled output comparison for the solver-tolerance study (V9) and MATLAB ↔ Python (V6).

Owner, decisions.md D20 item 15: an output x passes when |Δx| ≤ tol·scale_x, with
- powers (``POWER_KEYS``): scale = P_total of the reference case, so a chiller trim near zero
  or an exact zero (free cooling, fans off) is judged against the plant, not against itself;
- temperatures (names starting ``T_``): scale = the reference temperature in kelvin (a relative
  error in °C is ill-defined near 0 °C);
- everything else (flows, pressures, speeds, pPUE, Re, κ): scale = |reference value|.
"""

import math

KELVIN_OFFSET = 273.15
POWER_KEYS = ("P_IT_W", "W_pump_tcs_W", "W_pump_fws_W", "W_fan_W", "W_chiller_W", "P_cool_W",
              "P_total_W")


def output_scale(name: str, ref: dict) -> float:
    """Scale of output ``name`` for the comparison (D20 item 15), from the reference case."""
    if name in POWER_KEYS:
        return abs(ref["P_total_W"])
    if name.startswith("T_"):
        return ref[name] + KELVIN_OFFSET
    return abs(ref[name])


def _ratio(diff: float, scale: float) -> float:
    if diff == 0:
        return 0.0
    return diff / scale if scale > 0 else math.inf


def _errors(test: dict, ref: dict, names: list[str], scale) -> dict[str, float]:
    """|test − ref|/scale(name); NaN in both counts as equal (0), NaN in only one gives inf."""
    out = {}
    for k in names:
        a, b = test[k], ref[k]
        if math.isnan(a) or math.isnan(b):
            out[k] = 0.0 if math.isnan(a) and math.isnan(b) else math.inf
        else:
            out[k] = _ratio(abs(a - b), scale(k))
    return out


def scaled_errors(test: dict, ref: dict, names: list[str]) -> dict[str, float]:
    """|test − ref|/scale per output; pass when every value is <= the tolerance (D20).

    NaN in both (e.g. ``T_coil_out_C`` in chiller mode) counts as equal (0); NaN in only one,
    or a non-zero difference on a zero scale, gives inf.
    """
    return _errors(test, ref, names, lambda k: output_scale(k, ref))


def relative_changes(test: dict, ref: dict, names: list[str]) -> dict[str, float]:
    """Plain |test − ref|/|ref| per output, for information only (validation.md V9).

    Same NaN rules as ``scaled_errors``.
    """
    return _errors(test, ref, names, lambda k: abs(ref[k]))
