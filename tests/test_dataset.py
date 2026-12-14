"""Operating dataset (SPEC §9; decisions.md D25): sampler, chunked generation, checks, metadata
and files. The MATLAB side runs through ``scripts/generate_dataset.py``; here a fake engine
stands in for it."""

import json
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from dcct.data.generate import check_dataset, generate
from dcct.data.io import (
    OFFICIAL_DIR,
    check_official,
    dataset_metadata,
    dataset_paths,
    feasible_for,
    file_sha256,
    stored_table,
    write_dataset,
)
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import FLAGS, REQUIRED_INPUTS, solve_rack_batch
from test_solve_rack import OUT_OF_RANGE, RUNAWAY

SCRIPT = REPO_ROOT / "scripts" / "generate_dataset.py"


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def bounds():
    return load_config(REPO_ROOT / "config" / "sampling_bounds.json")


@pytest.fixture(scope="module")
def table(cfg):
    """Golden, runaway and out-of-range rows: two ok rows and both kinds of failed row."""
    golden = cfg["golden_rack_inputs"]
    rows = [golden, golden | RUNAWAY, golden | OUT_OF_RANGE, golden | {"u": 0.5}]
    return pd.DataFrame(rows)[list(REQUIRED_INPUTS)].astype(float)


@pytest.fixture(scope="module")
def serial(table):
    return generate(table, "python", workers=1, chunk_rows=3)


@pytest.fixture(scope="module")
def stored(serial):
    return stored_table(serial[0])


@pytest.fixture(scope="module")
def reference(cfg, table):
    out = solve_rack_batch(table, cfg)
    return out.astype({"iterations": "float64"})


def test_sample_is_float64_inside_the_bounds_with_an_exact_topology_split(bounds):
    sample = sobol_inputs(bounds, 8, DATASET_SEED)
    assert list(sample.columns) == list(REQUIRED_INPUTS)
    assert len(sample) == 256
    assert (sample.dtypes == "float64").all()  # MATLAB would read a Parquet int64 as int64
    for k in REQUIRED_INPUTS[:-1]:
        assert sample[k].between(bounds[k]["min"], bounds[k]["max"]).all(), k
    assert sample["gpus_in_series"].value_counts().to_dict() == {1.0: 128, 2.0: 128}


def test_sample_is_set_by_the_seed(bounds):
    a = sobol_inputs(bounds, 4, DATASET_SEED)
    pd.testing.assert_frame_equal(a, sobol_inputs(bounds, 4, DATASET_SEED), check_exact=True)
    assert not a.equals(sobol_inputs(bounds, 4, DATASET_SEED + 1))


def test_chunked_run_equals_one_batch_and_keeps_failed_rows(serial, reference):
    out, chunks = serial
    pd.testing.assert_frame_equal(out, reference, check_exact=True)
    assert list(out["status"]) == ["ok", "runaway", "out_of_property_range", "ok"]
    assert [c["rows"] for c in chunks] == [3, 1]
    assert all(c["solve_s"] > 0 for c in chunks)


def test_worker_processes_give_the_same_table_in_the_same_order(table, serial):
    out, _ = generate(table, "python", workers=2, chunk_rows=1)
    pd.testing.assert_frame_equal(out, serial[0], check_exact=True)


@pytest.mark.parametrize("kwargs", [{"backend": "fortran"}, {"workers": 0}, {"chunk_rows": 0}])
def test_bad_run_settings_raise(table, kwargs):
    with pytest.raises(ValueError):
        generate(table, **({"backend": "python", "workers": 1} | kwargs))


def test_matlab_backend_passes_chunks_through_parquet(monkeypatch, tmp_path, cfg, table, serial):
    def fake_batch(in_path, out_path, nargout):
        assert nargout == 1
        solve_rack_batch(pd.read_parquet(in_path), cfg).to_parquet(out_path, index=False)
        return 1.5

    engine = SimpleNamespace(addpath=lambda *p, nargout: None, v6_matlab_batch=fake_batch,
                             quit=lambda: None)
    fake = SimpleNamespace(engine=SimpleNamespace(start_matlab=lambda: engine))
    monkeypatch.setitem(sys.modules, "matlab", fake)
    monkeypatch.setitem(sys.modules, "matlab.engine", fake.engine)
    out, chunks = generate(table, "matlab", workers=1, chunk_rows=3, work_dir=tmp_path)
    pd.testing.assert_frame_equal(out, serial[0], check_exact=True)
    assert [c["solve_s"] for c in chunks] == [1.5, 1.5]


def test_stored_table_does_not_depend_on_the_w_class(table, serial, stored):
    assert not {"C3", "feasible", "w_class"} & set(stored.columns)
    kept = [c for c in serial[0].columns if c not in ("C3", "feasible")]
    pd.testing.assert_frame_equal(stored[kept], serial[0][kept], check_exact=True)
    assert list(stored["feasible_ex_C3"]) == [1.0, 0.0, 0.0, 1.0]  # runaway, out of range: 0
    assert stored.loc[1, "C1"] == 1 and stored.loc[2, "C4"] == 1


def test_feasibility_is_unknown_when_the_flags_are(cfg, serial):
    batch = serial[0].assign(**dict.fromkeys(FLAGS, np.nan))  # a not_converged row
    assert feasible_for(stored_table(batch), "W40", cfg).isna().all()
    hot = stored_table(batch).assign(T_fws_set=99.0)
    assert feasible_for(hot, "W40", cfg).isna().all()


def test_unknown_w_class_raises(cfg, stored):
    with pytest.raises(ValueError, match="w_class"):
        feasible_for(stored, "W99", cfg)


def _assert_helper_matches_solver(sample, backend, workers, cfg):
    """``feasible_for`` on the stored table equals solve_rack's own ``feasible`` per class."""
    stored = {}
    for w_class in ("W32", "W40"):
        batch, _ = generate(sample.assign(w_class=w_class), backend, workers, chunk_rows=128)
        stored[w_class] = stored_table(batch).drop(columns="w_class")
        helper = feasible_for(stored[w_class], w_class, cfg)
        pd.testing.assert_series_equal(helper, batch["feasible"], check_exact=True)
        assert set(helper) == {0.0, 1.0}
    pd.testing.assert_frame_equal(stored["W32"], stored["W40"], check_exact=True)


def test_helper_matches_the_solver_for_each_class(bounds, table, cfg):
    sample = pd.concat([sobol_inputs(bounds, 6, DATASET_SEED), table], ignore_index=True)
    _assert_helper_matches_solver(sample, "python", 1, cfg)


@pytest.mark.slow
@pytest.mark.parametrize("backend", ["python", "matlab"])
def test_helper_matches_the_solver_on_the_1024_row_trial(bounds, cfg, backend):
    if backend == "matlab":
        pytest.importorskip("matlab.engine")
    _assert_helper_matches_solver(sobol_inputs(bounds, 10, DATASET_SEED), backend, 8, cfg)


def test_check_passes_a_good_dataset(table, stored):
    check_dataset(stored, table)


@pytest.mark.parametrize("change,message", [
    (lambda t: t.assign(u=t["u"] * 0.5), "inputs"),
    (lambda t: t.head(3), "inputs"),
    (lambda t: t.drop(columns="T_j_max"), "missing"),
    (lambda t: t.assign(kappa_max=1.0), "V13"),
    (lambda t: t.assign(kappa_max=np.nan), "V13"),
    (lambda t: t.assign(feasible=1.0), "W-class"),
    (lambda t: t.assign(C3=0.0), "W-class"),
    (lambda t: t.assign(feasible_ex_C3=1.0), "disagrees"),
    (lambda t: t.assign(C2=1.0), "disagrees"),
])
def test_check_rejects_a_bad_dataset(table, stored, change, message):
    with pytest.raises(ValueError, match=message):
        check_dataset(change(stored), table)


def test_official_dataset_needs_a_clean_git_tree(tmp_path):
    with pytest.raises(RuntimeError, match="uncommitted"):
        check_official({"git_dirty": True}, OFFICIAL_DIR)
    check_official({"git_dirty": False}, OFFICIAL_DIR)
    check_official({"git_dirty": True}, tmp_path)  # trial run


def test_hash_ignores_line_endings(tmp_path):
    (tmp_path / "lf").write_bytes(b"a\nb\n")
    (tmp_path / "crlf").write_bytes(b"a\r\nb\r\n")
    (tmp_path / "other").write_bytes(b"a\nc\n")
    assert file_sha256(tmp_path / "lf") == file_sha256(tmp_path / "crlf")
    assert file_sha256(tmp_path / "lf") != file_sha256(tmp_path / "other")


def _metadata(out, chunks):
    return dataset_metadata(out, chunks, version=1, seed=7, log2_n=2, backend="python",
                            workers=1, chunk_rows=3, wall_s=2.0, started={"git_commit": "x"})


def test_metadata_records_provenance_results_and_timing(serial, stored):
    meta = _metadata(stored, serial[1])
    assert meta["rows"] == 4 and meta["seed"] == 7 and meta["backend"] == "python"
    assert meta["feasible_ex_C3_share"] == 0.5
    assert meta["feasible_share_by_class"] == {"W32": 0.5, "W40": 0.5}
    assert not {"w_class", "feasible_share"} & set(meta)
    assert meta["status"]["ok"] == {"count": 2, "share": 0.5}
    assert sum(m["count"] for m in meta["mode"].values()) == 2  # failed rows have no mode
    assert 0 < meta["kappa_max"] < 1
    assert meta["provenance"] == {"git_commit": "x"} and meta["changed_during_run"]
    assert {"dcct", "python", "numpy", "scipy", "CoolProp", "matlabengine"} <= set(meta["versions"])
    assert meta["timing"]["wall_s"] == 2.0 and len(meta["timing"]["chunks"]) == 2
    assert meta["timing"]["mean_ms_per_solve"] > 0
    json.dumps(meta, allow_nan=False)


def test_write_dataset_writes_both_files_and_never_overwrites(tmp_path, serial, stored):
    out, meta = stored, _metadata(stored, serial[1])
    parquet, sidecar = write_dataset(out, meta, 1, tmp_path)
    assert (parquet, sidecar) == dataset_paths(1, tmp_path)
    assert parquet.name == "operating_v1.parquet" and sidecar.name == "operating_v1.json"
    pd.testing.assert_frame_equal(pd.read_parquet(parquet), out, check_dtype=False)
    assert json.loads(sidecar.read_text()) == meta
    with pytest.raises(FileExistsError):
        write_dataset(out, meta, 1, tmp_path)


def test_script_writes_a_dataset_and_refuses_to_replace_it(tmp_path):
    command = [sys.executable, str(SCRIPT), "--version", "1", "--backend", "python",
               "--workers", "1", "--log2-n", "2", "--out-dir", str(tmp_path)]
    subprocess.run(command, check=True)
    meta = json.loads((tmp_path / "operating_v1.json").read_text())
    assert meta["rows"] == 4 and len(meta["provenance"]["git_commit"]) == 40
    assert set(meta["provenance"]["sha256"]) == {"reference_rack.json", "sampling_bounds.json",
                                                 "pg25.csv", "water.csv"}
    again = subprocess.run(command, capture_output=True, text=True)
    assert again.returncode != 0 and "exists" in again.stderr
