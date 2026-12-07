"""props(): linear interpolation of the committed CoolProp tables (SPEC §5.1)."""

import csv
from pathlib import Path

import pytest

from dcct.physics.props import props

PG25_CSV = Path(__file__).resolve().parents[1] / "data" / "properties" / "pg25.csv"


def _csv_row(T_C):
    with PG25_CSV.open() as fh:
        return next(r for r in csv.DictReader(fh) if float(r["T_C"]) == T_C)


def test_grid_point_returns_table_row_exactly():
    row = _csv_row(40.0)
    p = props("pg25", 40.0)
    for key in ("rho", "cp", "k", "mu"):
        assert p[key] == float(row[key])


def test_midpoint_is_linear_interpolation():
    lo, hi = props("pg25", 40.0), props("pg25", 40.5)
    mid = props("pg25", 40.25)
    for key in ("rho", "cp", "k", "mu"):
        assert mid[key] == pytest.approx(0.5 * (lo[key] + hi[key]), rel=1e-12)


@pytest.mark.parametrize("T_C", [-0.1, 80.1])
def test_out_of_range_raises(T_C):
    with pytest.raises(ValueError, match="outside"):
        props("pg25", T_C)


def test_unknown_fluid_raises():
    with pytest.raises(FileNotFoundError):
        props("glycerol", 40.0)
