"""Generate the operating dataset (SPEC §9; decisions.md D25).

    python scripts/generate_dataset.py --version 1                    # MATLAB, 8 processes
    python scripts/generate_dataset.py --version 2 --backend python   # fallback

Writes data/generated/operating_v{N}.parquet and its .json sidecar. Commit first: the script
refuses to write there with uncommitted changes (trial runs: use --out-dir). An existing version
is never replaced.
"""

import argparse
import logging
import sys
import time
from pathlib import Path

from dcct.data.generate import BACKENDS, CHUNK_ROWS, check_dataset, generate
from dcct.data.io import (
    OFFICIAL_DIR,
    check_new_version,
    check_official,
    dataset_metadata,
    provenance,
    stored_table,
    write_dataset,
)
from dcct.data.sampling import DATASET_LOG2_N, DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config

DEFAULT_WORKERS = 8


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", type=int, required=True)
    parser.add_argument("--backend", choices=BACKENDS, default="matlab")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--log2-n", type=int, default=DATASET_LOG2_N)
    parser.add_argument("--out-dir", type=Path, default=OFFICIAL_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(format="%(message)s")
    logging.getLogger("dcct.data").setLevel(logging.INFO)

    out_dir = args.out_dir.resolve()
    check_new_version(args.version, out_dir)  # before the run, not after it
    started = provenance()
    check_official(started, out_dir)
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    table = sobol_inputs(bounds, args.log2_n, DATASET_SEED)
    start = time.perf_counter()
    batch, chunks = generate(table, args.backend, args.workers)
    wall_s = time.perf_counter() - start
    out = stored_table(batch)
    check_dataset(out, table)
    meta = dataset_metadata(out, chunks, version=args.version, seed=DATASET_SEED,
                            log2_n=args.log2_n, backend=args.backend, workers=args.workers,
                            chunk_rows=CHUNK_ROWS, wall_s=wall_s, started=started)
    parquet, _ = write_dataset(out, meta, args.version, out_dir)
    print({k: meta[k] for k in ("rows", "status", "mode", "feasible_ex_C3_share",
                                "feasible_share_by_class", "kappa_max")})
    print(f"{wall_s:.1f} s wall, {meta['timing']['mean_ms_per_solve']:.1f} ms per solve "
          f"({args.workers} workers) -> {parquet}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
