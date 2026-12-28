"""Annual simulation of policies A and B (SPEC §12; decisions.md D29).

    python scripts/run_annual.py --gate                    # 1-week trial per site, then stop
    python scripts/run_annual.py --version 1               # full year, Python, 8 processes
    python scripts/run_annual.py --version 1 --spot-check  # MATLAB re-solve of 1024 hours
    python scripts/run_annual.py --version 1 --leakage-sensitivity  # W32 vs W40, beta and f_leak
    python scripts/run_annual.py --version 1 --reports     # rewrite tables, figure from dataset

The full run writes data/generated/annual_v{N}.parquet and its JSON sidecar, and the tables
reports/annual_v{N}.{csv,md}, reports/annual_bias_<site>_v{N}.csv and the monthly energy
figure reports/figures/annual_monthly_energy_v{N}.png with its data
reports/annual_monthly_v{N}.csv. Commit first: it refuses data/generated/ with uncommitted
changes (trial runs: --out-dir). The tables stay "provisional"
until --spot-check passes: 1024 hours stratified over site x set point x workload are solved again
in MATLAB and must agree with the stored results (scaled error, as in D25). A failed hour in any
run stops the run; nothing is written and no total is formed.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

from dcct.annual.findings import sensitivity_table
from dcct.annual.report import monthly_energy, plot_monthly_energy, write_monthly_csv
from dcct.annual.simulate import (
    SENSITIVITY_CONFIG,
    annual_metadata,
    annual_summary,
    check_complete,
    gate_failures,
    gate_info,
    gate_plan,
    gate_weeks,
    leakage_sensitivity,
    plan_runs,
    run_gate,
    solve_all,
    spot_sample,
    write_reports,
)
from dcct.annual.weather import ANNUAL_CONFIG, load_weather
from dcct.crosscheck import compare_batches
from dcct.data.generate import generate
from dcct.data.io import OFFICIAL_DIR, check_official, file_sha256, provenance
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import REQUIRED_INPUTS

DEFAULT_WORKERS = 8
GATE_DIR = REPO_ROOT / "build" / "annual_trial"
REPORTS_DIR = REPO_ROOT / "reports"
FAILED_DIR = REPO_ROOT / "build" / "annual"


def annual_paths(version: int, out_dir: Path) -> tuple[Path, Path]:
    """``annual_v{version}.parquet`` and ``.json`` in ``out_dir``."""
    stem = Path(out_dir) / f"annual_v{version}"
    return stem.with_suffix(".parquet"), stem.with_suffix(".json")


def sensitivity_path(version: int, reports_dir: Path) -> Path:
    """``annual_leakage_sensitivity_v{version}.csv`` in ``reports_dir``."""
    return Path(reports_dir) / f"annual_leakage_sensitivity_v{version}.csv"


def rewrite_reports(args: argparse.Namespace, cfg: dict, rack_cfg: dict, hourly: pd.DataFrame,
                    provisional: bool) -> None:
    """Write tables, findings and monthly figure, with the leakage sensitivity if its CSV exists."""
    path = sensitivity_path(args.version, args.reports_dir)
    sens = pd.read_csv(path) if path.exists() else None
    write_reports(hourly, cfg, rack_cfg, args.version, args.reports_dir, provisional=provisional,
                  sensitivity=sens)
    figure = Path(args.reports_dir) / "figures" / f"annual_monthly_energy_v{args.version}.png"
    monthly = monthly_energy(hourly)
    csv = Path(args.reports_dir) / f"annual_monthly_v{args.version}.csv"
    write_monthly_csv(monthly, csv)
    plot_monthly_energy(monthly, cfg, figure, csv.name)


def run_gate_command(cfg: dict, rack_cfg: dict, weather: dict, out_dir: Path) -> int:
    """One week per site, every set point and workload, solved one row at a time with checks."""
    plan = plan_runs(weather, cfg, rack_cfg)
    starts = gate_weeks(weather, cfg)
    print("gate weeks:", {s: str(t) for s, t in starts.items()})
    start = time.perf_counter()
    result = run_gate(gate_plan(plan, starts, cfg), rack_cfg)
    print(f"{len(result)} solves in {time.perf_counter() - start:.0f} s")
    out_dir.mkdir(parents=True, exist_ok=True)
    result.to_csv(out_dir / "annual_gate.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(gate_info(result))
    failures = gate_failures(result, cfg)
    print("GATE FAILED:\n  " + "\n  ".join(failures) if failures else "gate passed")
    return 1 if failures else 0


def run_full_command(args: argparse.Namespace, cfg: dict, rack_cfg: dict, weather: dict) -> int:
    """Solve all runs, refuse any failed hour, write the dataset, sidecar and provisional tables."""
    out_dir = args.out_dir or OFFICIAL_DIR
    parquet, sidecar = annual_paths(args.version, out_dir)
    existing = [str(p) for p in (parquet, sidecar) if p.exists()]
    if existing:
        raise FileExistsError(f"annual version {args.version} exists: {existing}; use a new one")
    started = provenance()
    check_official(started, out_dir)
    n_hours = len(next(iter(weather.values())))
    start = time.perf_counter()
    hourly, _ = solve_all(plan_runs(weather, cfg, rack_cfg), rack_cfg, args.backend, args.workers)
    wall_s = time.perf_counter() - start
    try:
        check_complete(hourly, n_hours)
    except RuntimeError:
        FAILED_DIR.mkdir(parents=True, exist_ok=True)
        hourly.to_parquet(FAILED_DIR / f"failed_v{args.version}.parquet", index=False)
        raise
    meta = annual_metadata(hourly, cfg, started, version=args.version, backend=args.backend,
                           workers=args.workers, wall_s=wall_s,
                           gate_starts=gate_weeks(weather, cfg))
    out_dir.mkdir(parents=True, exist_ok=True)
    hourly.to_parquet(parquet, index=False)
    sidecar.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
    rewrite_reports(args, cfg, rack_cfg, hourly, provisional=True)
    print(f"{len(hourly)} hours in {wall_s:.0f} s -> {parquet}")
    print(annual_summary(hourly, cfg, rack_cfg).to_string())
    return 0


def matlab_compare(sample: pd.DataFrame, workers: int, tolerance: float
                   ) -> tuple[pd.DataFrame, pd.DataFrame, float, bool]:
    """Solve the inputs of stored hours again in MATLAB and compare (V6 rules; D25).

    MATLAB gets exactly what the Python solve got, each row's ``w_class`` included where the
    table has one (without it C3 would be judged for the default class).

    Returns:
        (``compare_batches`` summary, failures, worst scaled error [-], passed).
    """
    inputs = [*REQUIRED_INPUTS, *(["w_class"] if "w_class" in sample else [])]
    chunk_rows = -(-len(sample) // workers)  # one chunk per worker, so MATLAB runs in parallel
    matlab, _ = generate(sample[inputs], "matlab", workers, chunk_rows)
    summary, failures = compare_batches(sample.reset_index(drop=True), matlab)
    worst = float(summary["max_scaled_error"].max())
    return summary, failures, worst, bool(summary["passed"].all()) and worst <= tolerance


def run_spot_check_command(args: argparse.Namespace, cfg: dict, rack_cfg: dict) -> int:
    """MATLAB re-solve of stratified hours; the tables lose "provisional" only on a pass."""
    parquet, sidecar = annual_paths(args.version, args.out_dir or OFFICIAL_DIR)
    hourly, meta = pd.read_parquet(parquet), json.loads(sidecar.read_text())
    spec = cfg["spot_check"]
    sample = spot_sample(hourly, spec["rows"], spec["seed"])
    summary, failures, worst, passed = matlab_compare(sample, args.workers,
                                                      spec["scaled_error_max"])
    meta["spot_check"] = {"rows": len(sample), "seed": spec["seed"], "worst_scaled_error": worst,
                          "tolerance": spec["scaled_error_max"], "passed": passed}
    meta["provisional"] = not passed
    sidecar.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
    rewrite_reports(args, cfg, rack_cfg, hourly, provisional=not passed)
    print(summary.to_string())
    if not passed:
        print(f"SPOT CHECK FAILED: worst scaled error {worst:.3g} (tolerance "
              f"{spec['scaled_error_max']:g}); first failures:\n{failures.head(10)}")
    else:
        print(f"spot check passed on {len(sample)} hours, worst scaled error {worst:.3g}")
    return 0 if passed else 1


def run_sensitivity_command(args: argparse.Namespace, cfg: dict, rack_cfg: dict) -> int:
    """Re-solve B_W32 and B_W40 with one leakage parameter changed at a time; refresh the report."""
    parquet, sidecar = annual_paths(args.version, args.out_dir or OFFICIAL_DIR)
    hourly, meta = pd.read_parquet(parquet), json.loads(sidecar.read_text())
    started, start = provenance(), time.perf_counter()
    spec = load_config(SENSITIVITY_CONFIG)
    sens = leakage_sensitivity(hourly, spec, rack_cfg, args.workers)
    path = sensitivity_path(args.version, args.reports_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    sens.to_csv(path, index=False)
    meta["leakage_sensitivity"] = {
        "csv": path.name, "provenance": started,
        "sensitivity_config_sha256": file_sha256(SENSITIVITY_CONFIG),
        "wall_s": round(time.perf_counter() - start), "workers": args.workers}
    sidecar.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
    rewrite_reports(args, cfg, rack_cfg, hourly, provisional=meta["provisional"])
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(sensitivity_table(sens))
    return 0


def run_reports_command(args: argparse.Namespace, cfg: dict, rack_cfg: dict) -> int:
    """Rewrite the tables and findings from the stored dataset (no solves)."""
    parquet, sidecar = annual_paths(args.version, args.out_dir or OFFICIAL_DIR)
    meta = json.loads(sidecar.read_text())
    rewrite_reports(args, cfg, rack_cfg, pd.read_parquet(parquet), provisional=meta["provisional"])
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gate", action="store_true")
    parser.add_argument("--spot-check", action="store_true")
    parser.add_argument("--leakage-sensitivity", action="store_true")
    parser.add_argument("--reports", action="store_true")
    parser.add_argument("--version", type=int)
    parser.add_argument("--backend", choices=("python", "matlab"), default="python")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--reports-dir", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    if not args.gate and args.version is None:
        parser.error("--version is required unless --gate")
    cfg, rack_cfg = load_config(ANNUAL_CONFIG), load_config()
    weather = {s: load_weather(s, cfg, rack_cfg) for s in cfg["sites"]}
    if args.gate:
        return run_gate_command(cfg, rack_cfg, weather, args.out_dir or GATE_DIR)
    if args.spot_check:
        return run_spot_check_command(args, cfg, rack_cfg)
    if args.leakage_sensitivity:
        return run_sensitivity_command(args, cfg, rack_cfg)
    if args.reports:
        return run_reports_command(args, cfg, rack_cfg)
    return run_full_command(args, cfg, rack_cfg, weather)


if __name__ == "__main__":
    sys.exit(main())
