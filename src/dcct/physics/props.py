"""Fluid properties from the committed CoolProp tables (SPEC §5.1).

MATLAB and Python read the same CSV and interpolate linearly, so both implementations see
identical properties. Temperatures outside the table raise; nothing is extrapolated.
"""

from functools import cache

import numpy as np

from dcct.physics.config import REPO_ROOT

PROPERTY_DIR = REPO_ROOT / "data" / "properties"
COLUMNS = ("T_C", "rho", "cp", "k", "mu")


@cache
def _table(fluid: str) -> np.ndarray:
    table = np.loadtxt(PROPERTY_DIR / f"{fluid}.csv", delimiter=",", skiprows=1)
    table.setflags(write=False)
    return table


def props(fluid: str, T_C: float) -> dict[str, float]:
    """Linearly interpolated fluid properties at one temperature (SPEC §5.1).

    Args:
        fluid: table name, ``"pg25"`` or ``"water"`` [-].
        T_C: bulk temperature [°C]; must lie inside the table range (0–80 °C).

    Returns:
        dict with ``rho`` [kg/m³], ``cp`` [J/(kg·K)], ``k`` [W/(m·K)], ``mu`` [Pa·s].

    Raises:
        ValueError: ``T_C`` outside the table range.
        FileNotFoundError: no table for ``fluid``.
    """
    table = _table(fluid)
    T_grid_C = table[:, 0]
    if not T_grid_C[0] <= T_C <= T_grid_C[-1]:
        raise ValueError(
            f"props: T_C = {T_C} degC is outside the {fluid} table "
            f"[{T_grid_C[0]}, {T_grid_C[-1]}] degC; refusing to extrapolate"
        )
    return {
        name: float(np.interp(T_C, T_grid_C, table[:, col]))
        for col, name in enumerate(COLUMNS[1:], start=1)
    }
