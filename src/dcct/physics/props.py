"""Fluid properties from the committed CoolProp tables (SPEC §5.1).

MATLAB and Python read the same CSV and interpolate linearly, so both implementations see
identical properties. Temperatures outside the table raise; nothing is extrapolated.

Enthalpy (decisions.md D20): h(T) is the exact integral of the linearly interpolated c_p
column, piecewise quadratic per table interval with h(T_0) = 0. Every caloric term uses the
enthalpy secant c̄p = (h(T_b) − h(T_a))/(T_b − T_a), so energy balances close to round-off.
"""

import math
from functools import cache

import numpy as np

from dcct.physics.config import REPO_ROOT

PROPERTY_DIR = REPO_ROOT / "data" / "properties"
COLUMNS = ("T_C", "rho", "cp", "k", "mu")


class PropertyRangeError(ValueError):
    """Temperature or enthalpy outside the property table; never clamped or extrapolated (D20)."""


@cache
def _table(fluid: str) -> np.ndarray:
    table = np.loadtxt(PROPERTY_DIR / f"{fluid}.csv", delimiter=",", skiprows=1)
    table.setflags(write=False)
    return table


@cache
def _enthalpy_nodes(fluid: str) -> np.ndarray:
    """h at the table nodes [J/kg]: cumulative trapezoid of c_p, exact for linear c_p (D20)."""
    table = _table(fluid)
    T_C, cp = table[:, 0], table[:, 2]
    nodes = np.concatenate(([0.0], np.cumsum((cp[:-1] + cp[1:]) / 2 * np.diff(T_C))))
    nodes.setflags(write=False)
    return nodes


def _check_T(fluid: str, T_C: float, who: str) -> np.ndarray:
    T_grid_C = _table(fluid)[:, 0]
    if not T_grid_C[0] <= T_C <= T_grid_C[-1]:
        raise PropertyRangeError(
            f"{who}: T_C = {T_C} degC is outside the {fluid} table "
            f"[{T_grid_C[0]}, {T_grid_C[-1]}] degC; refusing to extrapolate"
        )
    return T_grid_C


def props(fluid: str, T_C: float) -> dict[str, float]:
    """Linearly interpolated fluid properties at one temperature (SPEC §5.1).

    Args:
        fluid: table name, ``"pg25"`` or ``"water"`` [-].
        T_C: bulk temperature [°C]; must lie inside the table range (0–80 °C).

    Returns:
        dict with ``rho`` [kg/m³], ``cp`` [J/(kg·K)], ``k`` [W/(m·K)], ``mu`` [Pa·s], and
        ``cp_cal`` [J/(kg·K)], the c_p used in caloric terms (here the point value; the
        enthalpy secant in ``props_mean``, D20).

    Raises:
        PropertyRangeError: ``T_C`` outside the table range (a ``ValueError``).
        FileNotFoundError: no table for ``fluid``.
    """
    table = _table(fluid)
    T_grid_C = _check_T(fluid, T_C, "props")
    out = {
        name: float(np.interp(T_C, T_grid_C, table[:, col]))
        for col, name in enumerate(COLUMNS[1:], start=1)
    }
    return out | {"cp_cal": out["cp"]}


def enthalpy(fluid: str, T_C: float) -> float:
    """Specific enthalpy h(T) = ∫ c_p dT from the table's first node (D20).

    Exact integral of the linearly interpolated c_p: on interval i,
    h = H_i + c_p,i·d + s_i·d²/2 with d = T − T_i and s_i the c_p slope.

    Args:
        fluid: table name [-].
        T_C: temperature [°C], inside the table range.

    Returns:
        h [J/kg], relative to h(T_0) = 0.

    Raises:
        PropertyRangeError: ``T_C`` outside the table range.
    """
    T_grid_C = _check_T(fluid, T_C, "enthalpy")
    cp = _table(fluid)[:, 2]
    i = min(int(np.searchsorted(T_grid_C, T_C, side="right")) - 1, len(T_grid_C) - 2)
    d = T_C - T_grid_C[i]
    slope = (cp[i + 1] - cp[i]) / (T_grid_C[i + 1] - T_grid_C[i])
    return float(_enthalpy_nodes(fluid)[i] + cp[i] * d + slope * d * d / 2)


def enthalpy_inv(fluid: str, h_Jkg: float) -> float:
    """Temperature from specific enthalpy, the exact inverse of ``enthalpy`` (D20).

    On interval i, solves H_i + c_p,i·d + s_i·d²/2 = h for d with the cancellation-free root
    d = 2e/(c_p,i + √(c_p,i² + 2·s_i·e)), e = h − H_i. h is strictly increasing (c_p > 0), so
    the interval and the root are unique; closed form, no iteration.

    Args:
        fluid: table name [-].
        h_Jkg: specific enthalpy [J/kg], inside [h(T_0), h(T_N)].

    Returns:
        T [°C].

    Raises:
        PropertyRangeError: ``h_Jkg`` outside the table's enthalpy range.
    """
    table, nodes = _table(fluid), _enthalpy_nodes(fluid)
    T_grid_C, cp = table[:, 0], table[:, 2]
    if not nodes[0] <= h_Jkg <= nodes[-1]:
        raise PropertyRangeError(
            f"enthalpy_inv: h = {h_Jkg} J/kg is outside the {fluid} table "
            f"[{T_grid_C[0]}, {T_grid_C[-1]}] degC; refusing to extrapolate"
        )
    i = min(int(np.searchsorted(nodes, h_Jkg, side="right")) - 1, len(T_grid_C) - 2)
    e = h_Jkg - nodes[i]
    slope = (cp[i + 1] - cp[i]) / (T_grid_C[i + 1] - T_grid_C[i])
    return float(T_grid_C[i] + 2 * e / (cp[i] + math.sqrt(cp[i] * cp[i] + 2 * slope * e)))


def cp_mean(fluid: str, T_a_C: float, T_b_C: float) -> float:
    """Mean specific heat over [T_a, T_b] as the enthalpy secant (D20).

    Args:
        fluid: table name [-].
        T_a_C, T_b_C: interval ends [°C], inside the table range, either order.

    Evaluated without cancellation: Δh is split at the table nodes into positive lengths times
    mean c_p (inside one interval, c̄p = (c_p(T_a) + c_p(T_b))/2 exactly, h being quadratic
    there). Forming h(T_b) − h(T_a) directly loses every digit when T_b − T_a is a few ulps,
    which happens at u = 0 (a zero-heat plate returns T_out = T_in ± 1 ulp).

    Returns:
        c̄p = (h(T_b) − h(T_a))/(T_b − T_a) [J/(kg·K)]; the point c_p if T_a == T_b.

    Raises:
        PropertyRangeError: an end outside the table range.
    """
    T_grid_C = _check_T(fluid, T_a_C, "cp_mean")
    _check_T(fluid, T_b_C, "cp_mean")
    if T_a_C == T_b_C:
        return props(fluid, T_a_C)["cp"]
    lo, hi = min(T_a_C, T_b_C), max(T_a_C, T_b_C)
    cp, last = _table(fluid)[:, 2], len(T_grid_C) - 2
    i = min(int(np.searchsorted(T_grid_C, lo, side="right")) - 1, last)
    j = min(int(np.searchsorted(T_grid_C, hi, side="right")) - 1, last)

    def cp_at(k: int, T_C: float) -> float:
        return cp[k] + (cp[k + 1] - cp[k]) / (T_grid_C[k + 1] - T_grid_C[k]) * (T_C - T_grid_C[k])

    if i == j:
        return float((cp_at(i, lo) + cp_at(i, hi)) / 2)
    H = _enthalpy_nodes(fluid)
    dh = ((T_grid_C[i + 1] - lo) * (cp_at(i, lo) + cp[i + 1]) / 2 + (H[j] - H[i + 1])
          + (hi - T_grid_C[j]) * (cp[j] + cp_at(j, hi)) / 2)
    return float(dh / (hi - lo))


def props_mean(fluid: str, T_a_C: float, T_b_C: float) -> dict[str, float]:
    """Properties of a component whose fluid runs from T_a to T_b (SPEC §5.1; D20).

    ρ, c_p, k, μ (hence Pr) at the mean temperature (T_a + T_b)/2; ``cp_cal`` is the enthalpy
    secant over [T_a, T_b], used only in caloric terms (R_cal, capacity rates).

    Args:
        fluid: table name [-].
        T_a_C, T_b_C: inlet and outlet temperatures [°C], inside the table range.

    Returns:
        ``props`` dict with ``cp_cal`` = ``cp_mean(fluid, T_a_C, T_b_C)``.

    Raises:
        PropertyRangeError: a temperature outside the table range.
    """
    return props(fluid, (T_a_C + T_b_C) / 2) | {"cp_cal": cp_mean(fluid, T_a_C, T_b_C)}
