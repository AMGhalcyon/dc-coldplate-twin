"""Generate fluid property tables for MATLAB and Python (SPEC §5.1).

Writes ``data/properties/pg25.csv`` (PG25 coolant, ``INCOMP::MPG[0.25]``) and
``data/properties/water.csv`` (FWS water) over 0-80 degC in 0.5 K steps at 200 kPa.

Columns: ``T_C`` [degC], ``rho`` [kg/m3], ``cp`` [J/kg/K], ``k`` [W/m/K], ``mu`` [Pa.s].
Both implementations read these CSVs and interpolate linearly, so properties are identical.

CoolProp (Bell et al. 2014, doi:10.1021/ie4033999) expects temperature in kelvin and
pressure in pascal.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from CoolProp.CoolProp import PropsSI

PRESSURE_PA = 200e3
T_MIN_C = 0.0
T_MAX_C = 80.0
T_STEP_C = 0.5
KELVIN_OFFSET = 273.15

FLUIDS = {
    "pg25": "INCOMP::MPG[0.25]",
    "water": "Water",
}
# CoolProp output keys: D density, C cp, L conductivity, V viscosity.
COLUMNS = (("rho", "D"), ("cp", "C"), ("k", "L"), ("mu", "V"))

DEFAULT_OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "properties"


def temperatures_C() -> list[float]:
    """Return the table temperature grid [degC], 0 to 80 in 0.5 steps."""
    n_steps = round((T_MAX_C - T_MIN_C) / T_STEP_C)
    return [T_MIN_C + i * T_STEP_C for i in range(n_steps + 1)]


def build_rows(fluid: str) -> list[dict[str, float]]:
    """Evaluate one fluid on the temperature grid at ``PRESSURE_PA``."""
    rows = []
    for T_C in temperatures_C():
        T_K = T_C + KELVIN_OFFSET
        row = {"T_C": T_C}
        for name, key in COLUMNS:
            row[name] = PropsSI(key, "T", T_K, "P", PRESSURE_PA, fluid)
        rows.append(row)
    return rows


def write_table(path: Path, rows: list[dict[str, float]]) -> None:
    """Write rows to ``path`` as CSV with the SPEC §5.1 column order."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["T_C", *[c[0] for c in COLUMNS]])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: repr(float(v)) for k, v in row.items()})


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)
    for stem, fluid in FLUIDS.items():
        out_path = args.out_dir / f"{stem}.csv"
        write_table(out_path, build_rows(fluid))
        print(f"wrote {out_path} ({fluid})")


if __name__ == "__main__":
    main()
