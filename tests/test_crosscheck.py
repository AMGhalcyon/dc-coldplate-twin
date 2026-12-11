"""V6 MATLAB ↔ Python comparison (SPEC §8 V6; decisions.md D23). The MATLAB side runs through
``scripts/v6_cross_check.py``; these tests cover the sample and the comparison rules."""

import math
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from dcct.bridge.matlab_engine import run_matlab
from dcct.crosscheck import EDGE_CASES, V6_TOL, compare_batches, v6_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import REQUIRED_INPUTS, solve_rack_batch
from test_solve_rack import sobol_table


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def inputs(cfg):
    return v6_inputs(cfg, load_config(REPO_ROOT / "config" / "sampling_bounds.json"))


@pytest.fixture(scope="module")
def batch(cfg, inputs):
    """Golden, one switch row, the runaway row and the out-of-range row."""
    rows = inputs.tail(len(EDGE_CASES)).iloc[[0, 1, -2, -1]]
    return solve_rack_batch(rows, cfg)


def test_v6_inputs_are_v5_sobol_points_then_edge_rows(inputs, cfg):
    assert len(inputs) == 1024 + len(EDGE_CASES)
    assert list(inputs.columns) == list(REQUIRED_INPUTS)
    assert (inputs.dtypes == "float64").all()  # MATLAB would read a Parquet int64 as int64
    expected = sobol_table(1024)[list(REQUIRED_INPUTS)].astype(float)
    pd.testing.assert_frame_equal(inputs.head(1024), expected, check_exact=True)
    assert inputs.iloc[1024].to_dict() == cfg["golden_rack_inputs"]


def test_edge_rows_cover_modes_and_failures(cfg, inputs):
    out = solve_rack_batch(inputs.tail(len(EDGE_CASES)), cfg)
    # golden (25 °C), 40.68 / 40.70 (D22 switch), 24.94 / 24.96 (free/partial switch), failures
    assert list(out["mode"]) == ["partial", "partial", "chiller", "free", "partial", "", ""]
    assert list(out["status"])[-2:] == ["runaway", "out_of_property_range"]


def test_identical_batches_pass(batch):
    table, failures = compare_batches(batch, batch.copy())
    assert table["passed"].all()
    assert failures.empty
    assert (table["max_scaled_error"].dropna() == 0).all()


def test_numeric_difference_above_tolerance_fails_only_that_output(batch):
    py = batch.copy()
    py.loc[0, "V_tcs_lpm"] *= 1 + 10 * V6_TOL
    table, failures = compare_batches(py, batch)
    assert list(table.loc[~table["passed"], "output"]) == ["V_tcs_lpm"]
    assert failures[["row", "output"]].to_dict("records") == [{"row": 0, "output": "V_tcs_lpm"}]
    assert {"iterations_py", "iterations_ml"} <= set(failures.columns)


def test_difference_below_tolerance_passes(batch):
    py = batch.copy()
    py.loc[0, "V_tcs_lpm"] *= 1 + V6_TOL / 10
    assert compare_batches(py, batch)[0]["passed"].all()


@pytest.mark.parametrize("column,value", [("mode", "chiller"), ("status", "not_converged"),
                                          ("C1", 1.0), ("converged", False)])
def test_exact_column_mismatch_fails(batch, column, value):
    py = batch.copy()
    py.loc[0, column] = value
    table, failures = compare_batches(py, batch)
    assert list(table.loc[~table["passed"], "output"]) == [column]
    assert len(failures) == 1


def test_nan_on_one_side_fails(batch):
    py = batch.copy()
    py.loc[0, "T_j_max"] = math.nan
    table, _ = compare_batches(py, batch)
    row = table.set_index("output").loc["T_j_max"]
    assert not row["passed"] and np.isinf(row["max_scaled_error"])


@pytest.mark.parametrize("change", [lambda t: t.assign(u=t["u"] * 0.5), lambda t: t.head(2)])
def test_different_inputs_raise(batch, change):
    with pytest.raises(ValueError, match="same inputs"):
        compare_batches(change(batch), batch)


def test_run_matlab_calls_function_and_quits_even_on_error(monkeypatch):
    calls = []

    def boom(*args, nargout):
        calls.append(("v6_matlab_batch", args, nargout))
        raise RuntimeError("MATLAB failed")

    engine = SimpleNamespace(addpath=lambda *p, nargout: calls.append(("addpath", p, nargout)),
                             v6_matlab_batch=boom, quit=lambda: calls.append(("quit",)))
    fake = SimpleNamespace(engine=SimpleNamespace(start_matlab=lambda: engine))
    monkeypatch.setitem(sys.modules, "matlab", fake)
    monkeypatch.setitem(sys.modules, "matlab.engine", fake.engine)
    with pytest.raises(RuntimeError, match="MATLAB failed"):
        run_matlab("v6_matlab_batch", "in.parquet", "out.parquet")
    assert [c[0] for c in calls] == ["addpath", "v6_matlab_batch", "quit"]
    assert calls[1][1:] == (("in.parquet", "out.parquet"), 0)


def test_run_matlab_without_the_engine_says_so(monkeypatch):
    monkeypatch.setitem(sys.modules, "matlab", None)
    monkeypatch.setitem(sys.modules, "matlab.engine", None)
    with pytest.raises(RuntimeError, match="matlab.engine"):
        run_matlab("v6_matlab_batch")
