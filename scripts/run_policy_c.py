"""Policy C annual runs (SPEC §12; decisions.md D41).

    python scripts/run_policy_c.py                # trial: 4 hours per chunk, all in build/
    python scripts/run_policy_c.py --run          # clean tree: every hour, the official outputs
    python scripts/run_policy_c.py --spot-check   # MATLAB re-solve of stored hours (--trial too)
    python scripts/run_policy_c.py --reports      # rewrite the tables from the stored dataset
    python scripts/run_policy_c.py --repair --version 2 --max-z-steps 8   # unverified hours only

The optimizer runs in one chunk per site × workload × W-class; each finished chunk is a file in
data/generated/policy_c_<key>/, so the same command continues after a crash. A chunk is reused
only for the same commit, configs, weather and hours per chunk, and never on a dirty tree. Then
every chosen setting is solved again and the dataset policy_c_v{N}.parquet is written before any
report. --run refuses uncommitted changes and an existing version. A trial takes --hours per
chunk and writes to build/policy_c_trial/.

--repair reads version N-1, optimizes only its unverified hours with a higher cap and writes
version N (--trial: into build/, to rehearse). The source version is left as it is.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from dcct.annual.policy_c import (
    assemble,
    check_comparable,
    chunk_key,
    hour_table,
    repair_hours,
    run_provenance,
    solve_chunks,
    trial_hours,
    weather_hashes,
    write_reports,
)
from dcct.annual.simulate import spot_sample
from dcct.annual.weather import ANNUAL_CONFIG, load_weather
from dcct.data.io import OFFICIAL_DIR, check_official, file_sha256
from dcct.optimize.operational import load_optimize_config
from dcct.physics.config import REPO_ROOT, load_config
from dcct.surrogate.checks import predict_candidate
from run_annual import annual_paths, matlab_compare
from run_optimizer import _start_worker, _time_one, _worker, load_checked_model

TRIAL_DIR = REPO_ROOT / "build" / "policy_c_trial"
TRIAL_HOURS = 4
AB_VERSION = 1


def policy_paths(version: int, trial: bool) -> tuple[Path, Path, Path]:
    """(data folder, dataset parquet, reports folder); the sidecar is the parquet's ``.json``."""
    data = TRIAL_DIR / "data" if trial else OFFICIAL_DIR
    reports = TRIAL_DIR / "reports" if trial else REPO_ROOT / "reports"
    return data, data / f"policy_c_v{version}.parquet", reports


def load_baseline() -> tuple[pd.DataFrame, dict]:
    """The hourly A and B runs and their sidecar (``scripts/run_annual.py``)."""
    parquet, sidecar = annual_paths(AB_VERSION, OFFICIAL_DIR)
    return pd.read_parquet(parquet), json.loads(sidecar.read_text())


def report(parquet: Path, reports_dir: Path, cfg: dict, rack_cfg: dict,
           accept_changed: bool = False) -> bool:
    """Tables from the stored dataset; False if an hour is not clean (no totals then).

    Raises:
        RuntimeError: the tree or a config changed during the run (the second solve may then
            have used other code than the search) and ``accept_changed`` is False.
    """
    meta = json.loads(parquet.with_suffix(".json").read_text())
    if meta["changed_during_run"] and not accept_changed:
        raise RuntimeError(f"{parquet.name}: the tree or a config changed during the run; no "
                           "report. Check what changed, then --reports --accept-changed")
    hourly = pd.read_parquet(parquet)
    hourly_ab, meta_ab = load_baseline()
    check_comparable(meta_ab, meta["provenance"], meta["weather_csv_sha256"])
    clean = write_reports(hourly, hourly_ab, cfg, rack_cfg, meta["version"], reports_dir,
                          provisional=meta["provisional"], repair=meta.get("repair"))
    print(f"reports in {reports_dir}: " + ("all hours clean" if clean else
          f"{int((~hourly['clean']).sum())} hours NOT clean, no totals (D40)"))
    return clean


def run(args: argparse.Namespace, cfg: dict, rack_cfg: dict) -> int:
    """Optimize every chunk, solve the chosen settings again, write the dataset, then reports."""
    trial = not args.run
    data_dir, parquet, reports_dir = policy_paths(args.version, trial)
    sidecar = parquet.with_suffix(".json")
    started, weather_sha = run_provenance(), weather_hashes(cfg)
    check_official(started, data_dir)
    if not trial and (parquet.exists() or sidecar.exists()):
        raise FileExistsError(f"policy C version {args.version} exists; use a new one")
    check_comparable(load_baseline()[1], started, weather_sha)  # before the hours, not after
    weather = {s: load_weather(s, cfg, rack_cfg) for s in cfg["sites"]}
    table = hour_table(weather, cfg, rack_cfg)
    hours = args.hours if trial else None
    if trial:
        table = trial_hours(table, hours)
    folder = data_dir / f"policy_c_{chunk_key(started, weather_sha, hours)}"
    model = load_checked_model()
    others = sorted(p.name for p in data_dir.glob("policy_c_*") if p.is_dir() and p != folder)
    if others:
        print(f"note: chunk folders of another commit, config or size are not reused: {others}")
    print(f"{len(table)} problems on {args.workers} processes; chunks in {folder}", flush=True)
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_start_worker) as pool:
        chosen = solve_chunks(table, folder, lambda records: list(pool.map(_time_one, records)),
                              reuse=not started["git_dirty"])
    search_s = time.perf_counter() - start
    print("solving every chosen setting again", flush=True)
    hourly = assemble(table, chosen, rack_cfg, lambda t: predict_candidate(model, t),
                      args.workers)
    meta = {"version": args.version, "rows": len(hourly), "hours_per_chunk": hours,
            "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "provenance": started, "changed_during_run": run_provenance() != started,
            "weather_csv_sha256": weather_sha, "chunk_folder": folder.name,
            "workers": args.workers, "search_wall_s": search_s,  # this session only
            "search_seconds_sum": float(hourly["seconds"].sum()),  # all hours, resumed too
            "settings": load_optimize_config(),
            "opt_status_counts": {k: int(n) for k, n in
                                  hourly["opt_status"].value_counts().items()},
            "not_clean": int((~hourly["clean"]).sum()), "provisional": True, "spot_check": None}
    data_dir.mkdir(parents=True, exist_ok=True)
    hourly.to_parquet(parquet, index=False)
    sidecar.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
    print(f"{len(hourly)} hours -> {parquet}; search {search_s:.0f} s", flush=True)
    if meta["changed_during_run"]:
        print("WARNING: the tree or a config changed during the run", flush=True)
    return 0 if report(parquet, reports_dir, cfg, rack_cfg, args.accept_changed) else 1


def _start_repair_worker(max_z_steps: int) -> None:
    """The chunk run's worker with only the cap of margin steps changed."""
    _start_worker()
    _worker["settings"] = _worker["settings"] | {"max_z_steps": max_z_steps}


def repair(args: argparse.Namespace, cfg: dict, rack_cfg: dict) -> int:
    """Write version N: version N-1 with its unverified hours optimized again (D41).

    Raises:
        ValueError: ``--max-z-steps`` is missing or not above the source's cap.
        FileExistsError: version N exists.
        RuntimeError: a config or the weather differs from the source's, MATLAB disagrees on a
            repaired hour, or ``repair_hours``.
    """
    _, source, _ = policy_paths(args.version - 1, False)
    data_dir, parquet, reports_dir = policy_paths(args.version, args.trial)
    sidecar = parquet.with_suffix(".json")
    old_meta = json.loads(source.with_suffix(".json").read_text())
    cap_before = old_meta["settings"]["max_z_steps"]
    if args.max_z_steps is None or args.max_z_steps <= cap_before:
        raise ValueError(f"--repair needs --max-z-steps above {cap_before}")
    started, weather_sha = run_provenance(), weather_hashes(cfg)
    check_official(started, data_dir)
    if not args.trial and (parquet.exists() or sidecar.exists()):
        raise FileExistsError(f"policy C version {args.version} exists; use a new one")
    if (started["sha256"], weather_sha) != (old_meta["provenance"]["sha256"],
                                            old_meta["weather_csv_sha256"]):
        raise RuntimeError("repair: a config or the weather differs from the source version's")
    weather = {s: load_weather(s, cfg, rack_cfg) for s in cfg["sites"]}
    model = load_checked_model()
    with ProcessPoolExecutor(max_workers=1, initializer=_start_repair_worker,
                             initargs=(args.max_z_steps,)) as pool:
        hourly, records = repair_hours(
            pd.read_parquet(source), hour_table(weather, cfg, rack_cfg),
            lambda rows: list(pool.map(_time_one, rows)),
            lambda rows, chosen: assemble(rows, chosen, rack_cfg,
                                          lambda t: predict_candidate(model, t), 1))
    for r in records:
        print(json.dumps(r), flush=True)
    keys = ["site", "workload", "w_class", "time_local"]
    fixed = hourly[hourly[keys].astype(str).apply(tuple, axis=1).isin(
        [tuple(r[k] for k in keys) for r in records])]
    tolerance = cfg["spot_check"]["scaled_error_max"]
    summary, failures, worst, passed = matlab_compare(fixed, 1, tolerance)
    if not passed:  # nothing is written: a later --spot-check might not sample these hours
        raise RuntimeError(f"repair: MATLAB disagrees on the repaired hours:\n{failures.head(10)}")
    print(f"MATLAB on {len(fixed)} repaired hour(s): passed, worst scaled error {worst:.3g}",
          flush=True)
    meta = old_meta | {
        "version": args.version, "rows": len(hourly),
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "provenance": started, "changed_during_run": run_provenance() != started,
        "opt_status_counts": {k: int(n) for k, n in hourly["opt_status"].value_counts().items()},
        "not_clean": int((~hourly["clean"]).sum()),
        "provisional": not old_meta["spot_check"]["passed"],
        "repair": {"source_version": args.version - 1, "source_sha256": file_sha256(source),
                   "source_provenance": old_meta["provenance"],
                   "source_search_wall_s": old_meta["search_wall_s"],
                   "max_z_steps_before": cap_before, "max_z_steps": args.max_z_steps,
                   "reason": "unverified at the cap fixed before the run; raised by the owner "
                             "for these hours after seeing the result (D41)",
                   "hours": records,
                   "spot_check": {"rows": len(fixed), "worst_scaled_error": worst,
                                  "tolerance": tolerance, "passed": passed}}}
    data_dir.mkdir(parents=True, exist_ok=True)
    hourly.to_parquet(parquet, index=False)
    sidecar.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
    print(f"{len(hourly)} hours -> {parquet}", flush=True)
    clean = report(parquet, reports_dir, cfg, rack_cfg, args.accept_changed)
    return 0 if clean else 1


def spot_check(args: argparse.Namespace, cfg: dict, rack_cfg: dict) -> int:
    """MATLAB re-solve of stratified stored hours; "provisional" goes only on a pass."""
    _, parquet, reports_dir = policy_paths(args.version, args.trial)
    sidecar = parquet.with_suffix(".json")
    hourly, meta = pd.read_parquet(parquet), json.loads(sidecar.read_text())
    spec, limits = cfg["spot_check"], rack_cfg["constraints"]["w_class_limits_C"]
    sample = spot_sample(hourly, min(spec["rows"], len(hourly)), spec["seed"])
    warm = sample[(sample["w_class"] == "W40") & (sample["T_fws_set"] > limits["W32"])]
    print(f"{len(sample)} hours to MATLAB, {len(warm)} of them W40 above {limits['W32']} degC "
          f"(C3 = 0 in Python in {int((warm['C3'] == 0).sum())})", flush=True)
    summary, failures, worst, passed = matlab_compare(sample, args.workers,
                                                      spec["scaled_error_max"])
    meta["spot_check"] = {"rows": len(sample), "seed": spec["seed"], "worst_scaled_error": worst,
                          "tolerance": spec["scaled_error_max"], "passed": passed,
                          "w40_rows_above_w32_limit": len(warm)}
    meta["provisional"] = not passed
    sidecar.write_text(json.dumps(meta, indent=2, allow_nan=False) + "\n")
    report(parquet, reports_dir, cfg, rack_cfg, args.accept_changed)
    print(summary.to_string())
    print(f"spot check passed on {len(sample)} hours, worst scaled error {worst:.3g}" if passed
          else f"SPOT CHECK FAILED: worst scaled error {worst:.3g}; first failures:\n"
               f"{failures.head(10)}")
    return 0 if passed else 1


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="every hour (clean tree)")
    mode.add_argument("--spot-check", action="store_true")
    mode.add_argument("--reports", action="store_true")
    mode.add_argument("--repair", action="store_true", help="unverified hours of version N-1")
    parser.add_argument("--max-z-steps", type=int, help="cap of margin steps for --repair")
    parser.add_argument("--trial", action="store_true", help="use the trial's dataset")
    parser.add_argument("--accept-changed", action="store_true",
                        help="report a run whose tree changed while it ran (owner's call)")
    parser.add_argument("--hours", type=int, default=TRIAL_HOURS, help="trial hours per chunk")
    parser.add_argument("--version", type=int, default=1)
    parser.add_argument("--workers", type=int, default=None)
    args = parser.parse_args(argv)
    cfg, rack_cfg = load_config(ANNUAL_CONFIG), load_config()
    args.workers = args.workers or load_optimize_config()["timing"]["workers"]
    if args.repair:
        return repair(args, cfg, rack_cfg)
    if args.spot_check:
        return spot_check(args, cfg, rack_cfg)
    if args.reports:
        _, parquet, reports_dir = policy_paths(args.version, args.trial)
        return 0 if report(parquet, reports_dir, cfg, rack_cfg, args.accept_changed) else 1
    return run(args, cfg, rack_cfg)


if __name__ == "__main__":
    sys.exit(main())
