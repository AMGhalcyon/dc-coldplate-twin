"""Chunked, parallel generation of the operating dataset (SPEC §9; decisions.md D25).

Orchestration only, so it has no MATLAB twin. The MATLAB side is
``matlab/scripts/v6_matlab_batch.m``, which calls ``dcct.solve_rack_batch`` on each chunk.
"""

import logging
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from dcct.bridge.matlab_engine import run_matlab
from dcct.crosscheck import EXACT_COLUMNS
from dcct.data.io import CLASS_DEPENDENT, feasible_ex_c3
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import BATCH_COLUMNS, REQUIRED_INPUTS, solve_rack_batch

log = logging.getLogger(__name__)

BACKENDS = ("matlab", "python")
CHUNK_ROWS = 1024  # SPEC §9: batches of 1024
WORK_DIR = REPO_ROOT / "build" / "dataset"  # parquet exchange with MATLAB, one pair per chunk


def solve_chunk(chunk: pd.DataFrame, backend: str, stem: Path) -> tuple[pd.DataFrame, float]:
    """``solve_rack_batch`` on one chunk with the default config.

    Args:
        chunk: ``solve_rack`` inputs, one row per case [units as in ``solve_rack``].
        backend: ``"matlab"`` or ``"python"`` [-].
        stem: path prefix of the chunk's exchange files (MATLAB only) [-].

    Returns:
        (batch output; solve time without file or MATLAB start-up time [s]).
    """
    if backend == "python":
        start = time.perf_counter()
        out = solve_rack_batch(chunk, load_config())
        return out, time.perf_counter() - start
    inputs, outputs = Path(f"{stem}_in.parquet"), Path(f"{stem}_out.parquet")
    inputs.parent.mkdir(parents=True, exist_ok=True)
    outputs.unlink(missing_ok=True)  # never read an earlier run's results
    chunk.to_parquet(inputs, index=False)
    elapsed_s = run_matlab("v6_matlab_batch", str(inputs), str(outputs), nargout=1)
    return pd.read_parquet(outputs), elapsed_s


def generate(table: pd.DataFrame, backend: str, workers: int, chunk_rows: int = CHUNK_ROWS,
             work_dir: Path = WORK_DIR) -> tuple[pd.DataFrame, list[dict]]:
    """Solve every row of ``table`` in chunks, ``workers`` chunks at a time.

    Failed and infeasible rows are kept (SPEC §9). Any other error stops the run.

    Args:
        table: ``solve_rack`` inputs, one row per case [units as in ``solve_rack``].
        backend: ``"matlab"`` (one MATLAB process per running chunk) or ``"python"`` [-].
        workers: chunks solved at the same time; 1 runs in this process [-].
        chunk_rows: rows per chunk [-].
        work_dir: directory for the MATLAB exchange files [-].

    Returns:
        (batch output in the row order of ``table``, ``iterations`` as float64;
        one ``{"rows": [-], "solve_s": [s]}`` per chunk).

    Raises:
        ValueError: unknown backend, or ``workers`` or ``chunk_rows`` below 1.
    """
    if backend not in BACKENDS or workers < 1 or chunk_rows < 1:
        raise ValueError(f"generate: need backend in {BACKENDS}, workers >= 1 and chunk_rows >= 1, "
                         f"got {backend!r}, {workers}, {chunk_rows}")
    chunks = [table.iloc[i:i + chunk_rows] for i in range(0, len(table), chunk_rows)]
    jobs = (chunks, [backend] * len(chunks),
            [Path(work_dir) / f"chunk_{i:04d}" for i in range(len(chunks))])
    if workers == 1:
        results = _collect(map(solve_chunk, *jobs), len(chunks))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = _collect(pool.map(solve_chunk, *jobs), len(chunks))
    out = pd.concat([r for r, _ in results], ignore_index=True)
    # NaN on failed rows, so int64 only when a chunk has none; one dtype for every run.
    out = out.astype({"iterations": "float64"})
    return out, [{"rows": len(r), "solve_s": s} for r, s in results]


def _collect(results, n: int) -> list[tuple[pd.DataFrame, float]]:
    """Consume the chunk results in order, logging progress."""
    done = []
    for i, (out, solve_s) in enumerate(results, start=1):
        log.info("chunk %d/%d: %d rows in %.1f s", i, n, len(out), solve_s)
        done.append((out, solve_s))
    return done


def check_dataset(out: pd.DataFrame, table: pd.DataFrame) -> None:
    """Refuse a dataset that does not match its sample, breaks V13 or depends on the W-class.

    Args:
        out: the ``stored_table`` of the ``generate`` output [-].
        table: the sampled inputs it was solved from [-].

    Raises:
        ValueError: ``C3`` or ``feasible`` is stored (D25); a column is missing; the inputs are
            not bit-identical to ``table``; a solved row does not have leakage contraction
            factor κ < 1 (SPEC §8 V13, D14); or ``feasible_ex_C3`` disagrees with C1, C2, C4–C7.
    """
    stored = [c for c in CLASS_DEPENDENT if c in out.columns]
    if stored:
        raise ValueError(f"check_dataset: W-class-dependent columns {stored} must not be stored")
    expected = [c for c in (*REQUIRED_INPUTS, *BATCH_COLUMNS, *EXACT_COLUMNS, "feasible_ex_C3")
                if c not in CLASS_DEPENDENT]
    missing = [c for c in expected if c not in out.columns]
    if missing:
        raise ValueError(f"check_dataset: missing columns {missing}")
    inputs = list(REQUIRED_INPUTS)
    if not np.array_equal(out[inputs].to_numpy(float), table[inputs].to_numpy(float)):
        raise ValueError("check_dataset: the inputs differ from the sample")
    bad = out.index[(out["status"] == "ok") & ~(out["kappa_max"] < 1)]
    if len(bad):
        raise ValueError(f"check_dataset: V13 fails on {len(bad)} rows (kappa_max not < 1), "
                         f"first rows {list(bad[:5])}")
    if not np.array_equal(out["feasible_ex_C3"], feasible_ex_c3(out), equal_nan=True):
        raise ValueError("check_dataset: feasible_ex_C3 disagrees with C1, C2, C4-C7")
