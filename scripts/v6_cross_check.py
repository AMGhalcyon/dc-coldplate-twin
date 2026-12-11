"""V6: compare MATLAB and Python solve_rack_batch on the same inputs (SPEC §8; decisions.md D23).

    python scripts/v6_cross_check.py            # local: inputs, MATLAB (engine), compare
    python scripts/v6_cross_check.py inputs     # CI step 1: write inputs.parquet
    python scripts/v6_cross_check.py compare    # CI step 3, after v6_matlab_batch.m

Writes ``reports/v6_cross_check.csv`` and exits with status 1 if any output fails.
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

from dcct.bridge.matlab_engine import run_matlab
from dcct.crosscheck import compare_batches, v6_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack_batch

REPORT = REPO_ROOT / "reports" / "v6_cross_check.csv"


def write_inputs(inputs: Path, matlab_out: Path) -> None:
    inputs.parent.mkdir(parents=True, exist_ok=True)
    matlab_out.unlink(missing_ok=True)  # never compare against an earlier run's MATLAB results
    table = v6_inputs(load_config(), load_config(REPO_ROOT / "config" / "sampling_bounds.json"))
    table.to_parquet(inputs, index=False)
    print(f"{len(table)} cases -> {inputs}")


def compare(inputs: Path, matlab_out: Path) -> int:
    py = solve_rack_batch(pd.read_parquet(inputs), load_config())
    summary, failures = compare_batches(py, pd.read_parquet(matlab_out))
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(REPORT, index=False)
    print(summary.to_string(index=False))
    print("\nstatus:", py["status"].value_counts().to_dict())
    print("mode:", py["mode"].value_counts().to_dict())
    if failures.empty:
        print(f"V6 PASS: {len(py)} cases")
        return 0
    print(f"\nV6 FAIL: {failures['row'].nunique()} of {len(py)} cases")
    print(failures.head(50).to_string(index=False))
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", nargs="?", default="run", choices=("run", "inputs", "compare"))
    parser.add_argument("--dir", type=Path, default=REPO_ROOT / "build" / "v6")
    args = parser.parse_args(argv)
    work = args.dir.resolve()
    inputs, matlab_out = work / "inputs.parquet", work / "matlab.parquet"
    if args.step in ("run", "inputs"):
        write_inputs(inputs, matlab_out)
    if args.step == "run":
        run_matlab("v6_matlab_batch", str(inputs), str(matlab_out))
    return 0 if args.step == "inputs" else compare(inputs, matlab_out)


if __name__ == "__main__":
    sys.exit(main())
