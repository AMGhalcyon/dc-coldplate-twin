"""Property tables must reproduce the SPEC §5.1 sanity values (CoolProp, PG25 at 35 degC)."""

import csv
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_property_tables.py"


@pytest.fixture(scope="module")
def tables(tmp_path_factory):
    out_dir = tmp_path_factory.mktemp("properties")
    subprocess.run([sys.executable, str(SCRIPT), "--out-dir", str(out_dir)], check=True)
    return {
        stem: list(csv.DictReader((out_dir / f"{stem}.csv").open()))
        for stem in ("pg25", "water")
    }


def _row_at(rows, T_C):
    return next(r for r in rows if float(r["T_C"]) == T_C)


def test_grid_is_0_to_80_in_half_degree_steps(tables):
    for rows in tables.values():
        assert len(rows) == 161
        assert float(rows[0]["T_C"]) == 0.0
        assert float(rows[-1]["T_C"]) == 80.0


def test_pg25_at_35C_matches_spec_5_1(tables):
    row = _row_at(tables["pg25"], 35.0)
    assert float(row["rho"]) == pytest.approx(1012.5, rel=1e-3)
    assert float(row["cp"]) == pytest.approx(3957, rel=1e-3)
    assert float(row["k"]) == pytest.approx(0.481, rel=1e-2)
    assert float(row["mu"]) == pytest.approx(0.001542, rel=1e-2)


def test_pg25_viscosity_roughly_halves_between_25C_and_55C(tables):
    ratio = float(_row_at(tables["pg25"], 25.0)["mu"]) / float(_row_at(tables["pg25"], 55.0)["mu"])
    assert 1.6 < ratio < 2.6


def test_water_is_water(tables):
    row = _row_at(tables["water"], 20.0)
    assert float(row["rho"]) == pytest.approx(998.2, rel=1e-3)
    assert float(row["cp"]) == pytest.approx(4184, rel=2e-3)
