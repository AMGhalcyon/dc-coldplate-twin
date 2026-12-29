"""Best fixed setting per site, workload and W-class (decisions.md D41).

    python scripts/run_best_fixed.py            # trial: 48 hours per case, all in build/
    python scripts/run_best_fixed.py --run      # clean tree: every hour, the official outputs
    python scripts/run_best_fixed.py --reports  # rewrite the report from the stored dataset

Each case is searched and solved on its own process. The solved hours are checked against MATLAB
(as policy C), written to best_fixed_v{N}.parquet and only then reported. The report splits the
saving of policy C (the stored version, default 2) over B.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from dcct.annual.best_fixed import BEST_FIXED_CONFIG, best_fixed_case, write_reports
from dcct.annual.policy_c import (
    CHUNK_KEYS,
    check_comparable,
    hour_table,
    run_provenance,
    trial_hours,
    weather_hashes,
)
from dcct.annual.simulate import solve_all, spot_sample
from dcct.annual.weather import ANNUAL_CONFIG, load_weather
from dcct.data.io import OFFICIAL_DIR, check_official, file_sha256
from dcct.optimize.operational import load_optimize_config
from dcct.physics.config import REPO_ROOT, load_config
from run_annual import matlab_compare
from run_optimizer import _start_worker, _worker
from run_policy_c import load_baseline, policy_paths

TRIAL_DIR = REPO_ROOT / "build" / "best_fixed_trial"
TRIAL_HOURS = 48
C_VERSION = 2


def paths(version: int, trial: bool) -> tuple[Path, Path, Path]:
    """(data folder, dataset parquet, reports folder); the sidecar is the parquet's ``.json``."""
    data = TRIAL_DIR / "data" if trial else OFFICIAL_DIR
    reports = TRIAL_DIR / "reports" if trial else REPO_ROOT / "reports"
    return data, data / f"best_fixed_v{version}.parquet", reports


def load_policy_c(version: int) -> tuple[pd.DataFrame, dict, str]:
    """The stored policy C hours, their sidecar and the parquet's hash; refuses unclean hours."""
    _, parquet, _ = policy_paths(version, False)
    hourly, meta = pd.read_parquet(parquet), json.loads(parquet.with_suffix(".json").read_text())
    if meta["provisional"] or not hourly["clean"].all():
        raise RuntimeError(f"{parquet.name}: provisional or not clean; nothing to compare with")
    return hourly, meta, file_sha256(parquet)


def started_with() -> dict:
    """``run_provenance()`` with the hash of ``best_fixed.json``."""
    run = run_provenance()
    return run | {"sha256": run["sha256"]
                  | {BEST_FIXED_CONFIG.name: file_sha256(BEST_FIXED_CONFIG)}}


def _case(job: tuple[tuple[str, str, str], pd.DataFrame]) -> tuple[dict, pd.DataFrame | None]:
    """One case on a worker of ``_start_worker``."""
    key, hours = job
    cfg = _worker["cfg"]
    record, solved = best_fixed_case(
        _worker["model"], hours, key[2], cfg, _worker["settings"], load_config(BEST_FIXED_CONFIG),
        lambda t: solve_all(t, cfg, "python", 1)[0])
    if solved is not None:
        solved = solved.assign(setpoint=f"F_{key[2]}", z=record["z"])
    return dict(zip(CHUNK_KEYS, key, strict=True)) | record, solved


def run_cases(table: pd.DataFrame, workers: int) -> tuple[list[dict], pd.DataFrame]:
    """Every case of ``table``: (records and solved hours, both in the table's order).

    Raises:
        RuntimeError: no case was verified.
    """
    jobs = list(table.groupby(CHUNK_KEYS, sort=False))
    start, results = time.perf_counter(), {}
    # shortcut: nothing is saved until every case is done; save per case if a run takes hours
    with ProcessPoolExecutor(max_workers=workers, initializer=_start_worker) as pool:
        futures = {pool.submit(_case, job): i for i, job in enumerate(jobs)}
        for done, future in enumerate(as_completed(futures), 1):
            record, solved = results[futures[future]] = future.result()
            print(f"case {done}/{len(jobs)} {record['site']}_{record['workload']}_"
                  f"{record['w_class']}: {record['status']}, z {record['z']:.3f}, "
                  f"elapsed {time.perf_counter() - start:.0f} s", flush=True)
    ordered = [results[i] for i in range(len(jobs))]
    frames = [solved for _, solved in ordered if solved is not None]
    if not frames:
        raise RuntimeError(f"no case was verified: {[r['history'] for r, _ in ordered]}")
    return [record for record, _ in ordered], pd.concat(frames, ignore_index=True)


def spot_check(hourly: pd.DataFrame, cfg: dict, workers: int) -> dict:
    """MATLAB re-solve of stratified solved hours."""
    spec = cfg["spot_check"]
    sample = spot_sample(hourly, min(spec["rows"], len(hourly)), spec["seed"])
    summary, failures, worst, passed = matlab_compare(sample, workers, spec["scaled_error_max"])
    print(f"MATLAB spot check on {len(sample)} hours: worst scaled error {worst:.3g}, "
          + ("passed" if passed else f"FAILED:\n{summary.to_string()}\n{failures.head(10)}"),
          flush=True)
    return {"rows": len(sample), "seed": spec["seed"], "worst_scaled_error": worst,
            "tolerance": spec["scaled_error_max"], "passed": passed}


def report(parquet: Path, reports_dir: Path, cfg: dict, rack_cfg: dict) -> None:
    """The split from the stored dataset, against the policy C version it was made for.

    Raises:
        RuntimeError: the tree or a config changed during the run, or the policy C file differs.
    """
    meta = json.loads(parquet.with_suffix(".json").read_text())
    if meta["changed_during_run"]:
        raise RuntimeError(f"{parquet.name}: the tree or a config changed during the run")
    hourly_f = pd.read_parquet(parquet)
    hourly_c, _, sha = load_policy_c(meta["policy_c"]["version"])
    if sha != meta["policy_c"]["sha256"]:
        raise RuntimeError("policy C's file is not the one this run was compared with")
    if meta["hours_per_case"]:  # a trial: policy C over the same hours
        hourly_c = trial_hours(hourly_c, meta["hours_per_case"])
    write_reports(hourly_c, hourly_f, load_baseline()[0], meta["cases"], cfg, rack_cfg,
                  load_config(BEST_FIXED_CONFIG), meta["version"], reports_dir,
                  provisional=meta["provisional"])
    print(f"report in {reports_dir}")


def run(args: argparse.Namespace, cfg: dict, rack_cfg: dict) -> int:
    """Search and solve every case, check in MATLAB, write the dataset, then the report."""
    trial = not args.run
    data_dir, parquet, reports_dir = paths(args.version, trial)
    sidecar = parquet.with_suffix(".json")
    started, weather_sha = started_with(), weather_hashes(cfg)
    check_official(started, data_dir)
    if not trial and (parquet.exists() or sidecar.exists()):
        raise FileExistsError(f"best fixed version {args.version} exists; use a new one")
    check_comparable(load_baseline()[1], started, weather_sha)
    _, c_meta, c_sha = load_policy_c(args.policy_c)
    if (c_meta["weather_csv_sha256"] != weather_sha
            or any(started["sha256"][k] != v for k, v in c_meta["provenance"]["sha256"].items())):
        raise RuntimeError("policy C was made with other weather or configs")
    weather = {s: load_weather(s, cfg, rack_cfg) for s in cfg["sites"]}
    table = hour_table(weather, cfg, rack_cfg)
    if trial:
        table = trial_hours(table, args.hours)
    print(f"{table.groupby(CHUNK_KEYS).ngroups} cases, {len(table)} hours, "
          f"{args.workers} processes", flush=True)
    cases, hourly = run_cases(table, args.workers)
    checked = spot_check(hourly, cfg, args.workers)
    meta = {"version": args.version, "rows": len(hourly),
            "hours_per_case": args.hours if trial else None,
            "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "provenance": started, "changed_during_run": started_with() != started,
            "weather_csv_sha256": weather_sha, "settings": load_optimize_config(),
            "best_fixed": load_config(BEST_FIXED_CONFIG),
            "policy_c": {"version": args.policy_c, "sha256": c_sha}, "cases": cases,
            "spot_check": checked, "provisional": not checked["passed"]}
    data_dir.mkdir(parents=True, exist_ok=True)
    hourly.to_parquet(parquet, index=False)
    sidecar.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
    print(f"{len(hourly)} hours -> {parquet}", flush=True)
    report(parquet, reports_dir, cfg, rack_cfg)
    verified = all(case["status"] == "verified" for case in cases)
    return 0 if verified and checked["passed"] else 1


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="every hour (clean tree)")
    mode.add_argument("--reports", action="store_true")
    parser.add_argument("--trial", action="store_true", help="use the trial's dataset")
    parser.add_argument("--hours", type=int, default=TRIAL_HOURS, help="trial hours per case")
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--policy-c", type=int, default=C_VERSION, help="policy C version")
    parser.add_argument("--workers", type=int, default=None)
    args = parser.parse_args(argv)
    cfg, rack_cfg = load_config(ANNUAL_CONFIG), load_config()
    args.workers = args.workers or load_optimize_config()["timing"]["workers"]
    if args.reports:
        _, parquet, reports_dir = paths(args.version, args.trial)
        report(parquet, reports_dir, cfg, rack_cfg)
        return 0
    return run(args, cfg, rack_cfg)


if __name__ == "__main__":
    sys.exit(main())
