"""Dataset files: Parquet plus a JSON sidecar with provenance, results and timing (SPEC §9;
decisions.md D25).

The stored table does not depend on the W-class: ``C3`` and ``feasible`` are replaced by
``feasible_ex_C3``. Use ``feasible_for`` for the feasibility at a given class.
"""

import hashlib
import json
import platform
import subprocess
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path

import numpy as np
import pandas as pd

from dcct.physics.config import DEFAULT_CONFIG, REPO_ROOT, load_config
from dcct.physics.props import PROPERTY_DIR
from dcct.physics.solve_rack import FLAGS

HASHED_FILES = (DEFAULT_CONFIG, REPO_ROOT / "config" / "sampling_bounds.json",
                PROPERTY_DIR / "pg25.csv", PROPERTY_DIR / "water.csv")
PACKAGES = ("dcct", "numpy", "scipy", "CoolProp", "matlabengine")
OFFICIAL_DIR = REPO_ROOT / "data" / "generated"  # SPEC §9; trial runs go elsewhere
CLASS_DEPENDENT = ("C3", "feasible")             # never stored (D25)
FLAGS_EX_C3 = tuple(f for f in FLAGS if f != "C3")
SIDECAR_CLASSES = ("W32", "W40")                 # SPEC §12


def feasible_ex_c3(df: pd.DataFrame) -> pd.Series:
    """Feasibility without the W-class limit, from C1, C2 and C4–C7 (SPEC §5.8; D25).

    Args:
        df: table with the float flags of ``solve_rack_batch`` (1 violated / 0 / NaN) [-].

    Returns:
        Series of floats [-]: 0 if any of the flags is violated (so also for runaway and
        out_of_property_range rows), else NaN if any is unknown, else 1.
    """
    flags = df[list(FLAGS_EX_C3)]
    values = np.select([(flags == 1).any(axis=1), flags.isna().any(axis=1)], [0.0, np.nan], 1.0)
    return pd.Series(values, index=df.index, name="feasible_ex_C3")


def stored_table(batch: pd.DataFrame) -> pd.DataFrame:
    """``solve_rack_batch`` output as stored: ``feasible_ex_C3`` instead of ``C3``/``feasible``."""
    return batch.drop(columns=list(CLASS_DEPENDENT)).assign(feasible_ex_C3=feasible_ex_c3(batch))


def feasible_for(df: pd.DataFrame, w_class: str, cfg: dict) -> pd.Series:
    """Feasibility at one W-class: ``feasible_ex_C3`` and T_fws_set <= the class limit (C3).

    The only source of class-dependent feasibility for code that reads the dataset (D25).

    Args:
        df: stored dataset rows (``feasible_ex_C3`` [-], ``T_fws_set`` [°C]).
        w_class: key of ``constraints.w_class_limits_C``, e.g. ``"W40"`` [-].
        cfg: full config.

    Returns:
        Series of floats [-]: 1 feasible, 0 infeasible, NaN where ``feasible_ex_C3`` is NaN.

    Raises:
        ValueError: unknown ``w_class``.
    """
    limits = cfg["constraints"]["w_class_limits_C"]
    if w_class not in limits:
        raise ValueError(f"feasible_for: w_class must be one of {sorted(limits)}, got {w_class!r}")
    base = df["feasible_ex_C3"]
    return base.where(base.isna() | (df["T_fws_set"] <= limits[w_class]), 0.0).rename("feasible")


def file_sha256(path: Path) -> str:
    """SHA-256 of a text file with CRLF read as LF, so Windows and Linux agree [hex]."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def provenance() -> dict:
    """What the data is made from: git commit, uncommitted changes and input file hashes.

    Returns:
        dict: ``git_commit`` [-], ``git_dirty`` (tracked or untracked changes) [-],
        ``sha256`` {file name: hex} of the config, sampling bounds and property tables.
    """
    def git(*args: str) -> str:
        return subprocess.run(["git", "--no-optional-locks", *args], cwd=REPO_ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()

    return {"git_commit": git("rev-parse", "HEAD"),
            "git_dirty": bool(git("status", "--porcelain")),
            "sha256": {p.name: file_sha256(p) for p in HASHED_FILES}}


def _versions() -> dict:
    out = {"python": platform.python_version()}
    for name in PACKAGES:
        try:
            out[name] = package_version(name)
        except PackageNotFoundError:  # matlabengine is owner-installed and optional
            out[name] = None
    return out


def _counts(column: pd.Series) -> dict:
    """{value: count and share of all rows}, leaving out the blank mode of failed rows."""
    return {str(k): {"count": int(n), "share": int(n) / len(column)}
            for k, n in column[column != ""].value_counts().items()}


def dataset_metadata(out: pd.DataFrame, chunks: list[dict], *, version: int, seed: int,
                     log2_n: int, backend: str, workers: int, chunk_rows: int, wall_s: float,
                     started: dict) -> dict:
    """The sidecar of one dataset.

    Args:
        out: the ``stored_table`` of the ``generate`` output [-].
        chunks: its chunk log [rows: -, solve_s: s].
        version, seed, log2_n, backend, workers, chunk_rows: the run settings [-].
        wall_s: wall time of the whole generation [s].
        started: ``provenance()`` taken before the run; ``changed_during_run`` is true if it no
            longer holds.

    Returns:
        dict, JSON-serialisable. Chunk solve times include contention between workers, so
        ``mean_ms_per_solve`` is a single-process figure only for ``workers`` = 1. Feasible
        shares are of all rows.
    """
    cfg = load_config()
    kappa = out.loc[out["status"] == "ok", "kappa_max"].max()
    return {
        "version": version, "rows": len(out), "seed": seed, "log2_n": log2_n,
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "backend": backend, "workers": workers, "chunk_rows": chunk_rows,
        "provenance": started, "changed_during_run": provenance() != started,
        "versions": _versions(),
        "status": _counts(out["status"]), "mode": _counts(out["mode"]),
        "feasible_ex_C3_share": float((out["feasible_ex_C3"] == 1).mean()),
        "feasible_share_by_class": {c: float((feasible_for(out, c, cfg) == 1).mean())
                                    for c in SIDECAR_CLASSES},
        "kappa_max": None if pd.isna(kappa) else float(kappa),
        "timing": {"wall_s": wall_s, "chunks": chunks,
                   "mean_ms_per_solve": 1000 * sum(c["solve_s"] for c in chunks) / len(out)},
    }


def dataset_paths(version: int, out_dir: Path) -> tuple[Path, Path]:
    """``operating_v{version}.parquet`` and ``.json`` in ``out_dir`` (SPEC §9)."""
    stem = Path(out_dir) / f"operating_v{version}"
    return stem.with_suffix(".parquet"), stem.with_suffix(".json")


def load_dataset(version: int, out_dir: Path = OFFICIAL_DIR) -> tuple[pd.DataFrame, dict]:
    """Read a stored dataset and its sidecar, refusing one that cannot be trusted (D26, D31).

    Args:
        version: dataset version number [-].
        out_dir: directory of the Parquet file and sidecar [-].

    Returns:
        (the stored table, the sidecar dict).

    Raises:
        ValueError: the run used uncommitted changes, changed during the run, the config or
            property files differ from the recorded SHA-256, or the row count disagrees with
            the sidecar.
        FileNotFoundError: a file of this version is missing.
    """
    parquet, sidecar = dataset_paths(version, out_dir)
    meta = json.loads(sidecar.read_text())
    recorded = meta["provenance"]
    if recorded["git_dirty"]:
        raise ValueError(f"load_dataset: {parquet.name} was made with uncommitted changes")
    if meta["changed_during_run"]:
        raise ValueError(f"load_dataset: {parquet.name} changed during its run")
    now = {p.name: file_sha256(p) for p in HASHED_FILES}
    stale = [name for name, digest in recorded["sha256"].items() if now.get(name) != digest]
    if stale:
        raise ValueError(f"load_dataset: {stale} differ from the files {parquet.name} was made "
                         "with; regenerate the dataset or restore the files")
    df = pd.read_parquet(parquet)
    if len(df) != meta["rows"]:
        raise ValueError(f"load_dataset: {parquet.name} has {len(df)} rows, sidecar says "
                         f"{meta['rows']}")
    return df, meta


def check_official(started: dict, out_dir: Path) -> None:
    """Refuse the official dataset directory while the git tree has uncommitted changes (D25).

    Args:
        started: ``provenance()`` taken before the run.
        out_dir: target directory; only ``OFFICIAL_DIR`` is restricted [-].

    Raises:
        RuntimeError: ``git_dirty`` is true and ``out_dir`` is ``OFFICIAL_DIR``.
    """
    if started["git_dirty"] and Path(out_dir).resolve() == OFFICIAL_DIR.resolve():
        raise RuntimeError(f"uncommitted changes: commit before writing to {OFFICIAL_DIR}, or "
                           "use --out-dir for a trial run")


def check_new_version(version: int, out_dir: Path) -> None:
    """Raise ``FileExistsError`` if either file of this version already exists."""
    existing = [str(p) for p in dataset_paths(version, out_dir) if p.exists()]
    if existing:
        raise FileExistsError(f"dataset version {version} already exists: {existing}; "
                              "use a new --version")


def write_dataset(out: pd.DataFrame, metadata: dict, version: int,
                  out_dir: Path) -> tuple[Path, Path]:
    """Write the Parquet file and its sidecar; never replaces an existing version.

    Args:
        out: the ``stored_table`` of the ``generate`` output [-].
        metadata: ``dataset_metadata`` of the same table [-].
        version: dataset version number [-].
        out_dir: target directory, created if needed [-].

    Returns:
        (parquet path, sidecar path).

    Raises:
        FileExistsError: this version is already there.
    """
    check_new_version(version, out_dir)
    parquet, sidecar = dataset_paths(version, out_dir)
    parquet.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(parquet, index=False)
    sidecar.write_text(json.dumps(metadata, indent=2, allow_nan=False) + "\n")
    return parquet, sidecar
