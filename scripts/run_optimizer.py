"""Day 21: V-OPT and the optimizer timing sample (SPEC §11.1; decisions.md D40).

    python scripts/run_optimizer.py             # rehearsal: 2 conditions, small grid, build/
    python scripts/run_optimizer.py --sigmas    # recompute the margin sigmas, compare with config
    python scripts/run_optimizer.py --vopt      # clean tree: the one V-OPT run
    python scripts/run_optimizer.py --timing    # clean tree: time a sample of policy C hours

V-OPT optimizes the 20 conditions of ``vopt_conditions``, solves the whole settings grid at each
and passes if every status is ``verified`` and every solved P_total is at most ``vopt.gap_max``
above the best feasible grid point. It refuses uncommitted changes and an existing results CSV.
"""

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from dcct.annual.weather import ANNUAL_CONFIG, load_weather  # noqa: E402
from dcct.annual.workload import PROFILES  # noqa: E402
from dcct.data.io import HASHED_FILES, file_sha256, load_dataset, provenance  # noqa: E402
from dcct.optimize.operational import load_optimize_config  # noqa: E402
from dcct.optimize.verify import (  # noqa: E402
    VERIFIED,
    best_feasible,
    row_condition,
    timing_conditions,
    verified_optimum,
    vopt_conditions,
    vopt_grid,
)
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.surrogate.checks import predict_candidate  # noqa: E402
from dcct.surrogate.hybrid import comparison_splits  # noqa: E402
from dcct.surrogate.models import load_model  # noqa: E402
from dcct.surrogate.train import (  # noqa: E402
    SURROGATE_CONFIG,
    _rmse,
    _solved,
    load_surrogate_config,
)
from run_surrogate import BLUE, GRID, INK, ORANGE  # noqa: E402

MODEL = REPO_ROOT / "models" / "surrogate_final_v1.joblib"
FINAL_CONFIG = REPO_ROOT / "config" / "surrogate_final.json"
CLASS_COLOURS = {"W32": BLUE, "W40": ORANGE}
_worker: dict = {}  # model and settings of one timing process


def script_paths(root: Path) -> dict[str, Path]:
    """The three outputs and the cached solver grid."""
    return {"results": root / "reports" / "vopt_v1.csv",
            "figure": root / "reports" / "figures" / "vopt_gap.png",
            "timing": root / "reports" / "optimizer_timing_v1.csv",
            "grid": root / "data" / "generated" / "vopt_grid_v1.parquet"}


def load_checked_model():
    """The committed model, refused if a config or property table changed since it was saved."""
    recorded = json.loads(MODEL.with_suffix(".json").read_text())["config_sha256"]
    changed = [p.name for p in (*HASHED_FILES, SURROGATE_CONFIG, FINAL_CONFIG)
               if recorded.get(p.name) != file_sha256(p)]
    if changed:
        raise RuntimeError(f"{MODEL.name}: {', '.join(changed)} changed since the model was saved")
    return load_model(MODEL)


def _timed(model, row: dict, cfg: dict, settings: dict) -> dict:
    """One condition optimized and verified, as one CSV row."""
    cond = row_condition(pd.Series(row), cfg)
    start = time.perf_counter()
    result = verified_optimum(model, cond, cfg, settings)
    seconds = time.perf_counter() - start
    return (row | result | {k: json.dumps(result[k]) for k in ("violations", "history")}
            | {"seconds": seconds})


# --- V-OPT -------------------------------------------------------------------------------------

def solved_grid(conditions: pd.DataFrame, cfg: dict, settings: dict, workers: int,
                path: Path) -> pd.DataFrame:
    """``vopt_grid``, reused from ``path`` only for the same conditions, grid, files and commit."""
    run = provenance()
    what = conditions.to_csv(index=False) + json.dumps([settings["grid"], run["sha256"],
                                                        run["git_commit"], run["git_dirty"]])
    key = hashlib.sha256(what.encode()).hexdigest()
    sidecar = path.with_suffix(".json")
    # Never reused on a dirty tree: the key holds the commit, which does not cover edited code.
    if (not run["git_dirty"] and path.exists() and sidecar.exists()
            and json.loads(sidecar.read_text())["key"] == key):
        print(f"reusing {path.name}")
        return pd.read_parquet(path)
    solved = vopt_grid(conditions, cfg, settings, workers)
    path.parent.mkdir(parents=True, exist_ok=True)
    solved.to_parquet(path, index=False)
    sidecar.write_text(json.dumps({"key": key, "rows": len(solved)}) + "\n")
    return solved


def vopt_table(model, conditions: pd.DataFrame, cfg: dict, settings: dict, workers: int,
               grid_path: Path) -> pd.DataFrame:
    """One row per condition: the verified setting, the best solver grid point and the verdict."""
    results = [_timed(model, row, cfg, settings) for row in conditions.to_dict("records")]
    solved = solved_grid(conditions, cfg, settings, workers, grid_path)
    rows = []
    for i, result in enumerate(results):
        cond = row_condition(conditions.iloc[i], cfg)
        grid = best_feasible(solved[solved["condition"] == i], cond, cfg)
        gap_W = result["P_total_W"] - grid["grid_P_total_W"]
        rows.append(result | grid | {
            "gap_W": gap_W, "gap_pct": 100 * gap_W / grid["grid_P_total_W"],
            "gap_pct_of_cooling": 100 * gap_W / result["P_cool_W"],
            # False where there is no gap to judge (no feasible grid point, failed solve).
            "passed": bool(result["status"] == VERIFIED
                           and gap_W <= settings["vopt"]["gap_max"] * grid["grid_P_total_W"])})
    return pd.DataFrame(rows).assign(git_commit=provenance()["git_commit"])


def plot_gaps(table: pd.DataFrame, gap_max: float, path: Path) -> None:
    """Per condition: the gap to the best solver grid point, in percent of P_total and in watts."""
    names = [f"{r.w_class} {r.case} {r.site} {r.workload}".replace("_", " ")
             + ("" if r.passed else f"  FAIL: {r.status}") for r in table.itertuples()]
    y = list(range(len(table)))
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 0.34 * len(table) + 1.8), sharey=True,
                                      layout="constrained")
    for ax, column, label in ((left, "gap_pct", "gap [% of P_total]"),
                              (right, "gap_W", "gap [W]")):
        ax.barh(y, table[column], height=0.7, color=[CLASS_COLOURS[c] for c in table["w_class"]])
        ax.axvline(0.0, color=INK, lw=0.8)
        ax.grid(axis="x", color=GRID)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        ax.set_xlabel(label, color=INK)
    left.axvline(100 * gap_max, color=INK, lw=0.8, ls="--")
    left.set_yticks(y, names, fontsize=8.5)
    left.invert_yaxis()
    handles = [plt.Rectangle((0, 0), 1, 1, color=c, label=k) for k, c in CLASS_COLOURS.items()]
    handles.append(plt.Line2D([], [], color=INK, ls="--", label=f"limit {100 * gap_max:g} %"))
    fig.legend(handles=handles, loc="outside lower center", ncol=3, frameon=False)
    fig.suptitle("Optimized setting against the best feasible point of the solver grid "
                 "(below 0: better than the grid)", x=0.01, ha="left", fontsize=11, color=INK)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def run_vopt(model, conditions, cfg, settings, workers: int, paths: dict) -> None:
    table = vopt_table(model, conditions, cfg, settings, workers, paths["grid"])
    plot_gaps(table, settings["vopt"]["gap_max"], paths["figure"])
    paths["results"].parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(paths["results"], index=False)  # last: its existence means the run finished
    print(table[["w_class", "case", "site", "status", "n_rejected", "gap_W", "gap_pct",
                 "grid_n_not_converged", "seconds", "passed"]]
          .to_string(index=False, float_format=lambda v: f"{v:.4g}"))
    print(f"V-OPT: {'PASS' if table['passed'].all() else 'FAIL'}, passed "
          f"{int(table['passed'].sum())} of {len(table)}")


# --- timing --------------------------------------------------------------------------------------

def _start_worker() -> None:
    import torch

    torch.set_num_threads(1)  # one thread per process, as an annual run on several processes
    _worker.update(model=load_checked_model(), cfg=load_config(), settings=load_optimize_config())


def _time_one(row: dict) -> dict:
    return _timed(_worker["model"], row, _worker["cfg"], _worker["settings"])


def run_timing(conditions: pd.DataFrame, workers: int, n_problems: int, path: Path) -> None:
    """Time every condition on ``workers`` processes and scale to ``n_problems`` hours."""
    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers, initializer=_start_worker) as pool:
        table = pd.DataFrame(list(pool.map(_time_one, conditions.to_dict("records"))))
    wall_s = time.perf_counter() - start
    path.parent.mkdir(parents=True, exist_ok=True)
    table.assign(git_commit=provenance()["git_commit"], workers=workers).to_csv(path, index=False)
    s = table["seconds"]
    full_h = s.mean() * n_problems / workers / 3600
    print(f"{len(table)} hours on {workers} processes, wall {wall_s:.0f} s with start-up")
    print(f"seconds per hour: median {s.median():.2f}, mean {s.mean():.2f}, max {s.max():.2f}")
    print(f"status: {table['status'].value_counts().to_dict()}, "
          f"fallback {int(table['fallback'].sum())}, hours with a rejection "
          f"{int((table['n_rejected'] > 0).sum())}")
    print(f"estimate for {n_problems} hours: {full_h:.1f} h; every third hour: "
          f"{full_h / 3:.1f} h")


# --- the margin sigmas ---------------------------------------------------------------------------

def check_sigmas(model, settings: dict) -> None:
    """Validation RMSE of the five limited outputs against the values in the config."""
    scfg = load_surrogate_config()
    df, _ = load_dataset(scfg["dataset_version"])
    df = df.reset_index(drop=True)
    val = df.iloc[_solved(df, comparison_splits(df, scfg)["random"]["val"])]  # no test row
    pred = predict_candidate(model, val)
    wrong = []
    for name, sigma in settings["sigma"].items():
        rmse = _rmse(pred[name] - val[name])
        print(f"{name}: validation RMSE {rmse:.6g} over {len(val)} rows, config {sigma:g}")
        if float(f"{rmse:.2g}") != sigma:
            wrong.append(name)
    if wrong:
        raise RuntimeError(f"--sigmas: {', '.join(wrong)} differ from the config")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--vopt", action="store_true", help="the V-OPT run")
    mode.add_argument("--timing", action="store_true", help="time a sample of policy C hours")
    mode.add_argument("--sigmas", action="store_true", help="check the margin sigmas")
    args = parser.parse_args()
    import torch

    torch.set_num_threads(1)
    cfg, settings, annual = load_config(), load_optimize_config(), load_config(ANNUAL_CONFIG)
    model = load_checked_model()
    if args.sigmas:
        check_sigmas(model, settings)
        return
    paths = script_paths(REPO_ROOT)
    if args.vopt or args.timing:
        if provenance()["git_dirty"]:
            raise RuntimeError("uncommitted changes; commit first")
        if args.vopt and paths["results"].exists():
            raise RuntimeError(f"--vopt: {paths['results'].name} exists; V-OPT is run once")
    weather = {site: load_weather(site, annual, cfg) for site in annual["sites"]}
    n_problems = (sum(map(len, weather.values())) * len(PROFILES)
                  * len(annual["policies"]["w_classes"]))
    workers = settings["timing"]["workers"]
    if args.vopt:
        run_vopt(model, vopt_conditions(weather, annual, cfg, settings), cfg, settings, workers,
                 paths)
    elif args.timing:
        run_timing(timing_conditions(weather, annual, cfg, settings), workers, n_problems,
                   paths["timing"])
    else:
        paths = script_paths(REPO_ROOT / "build" / "rehearsal_opt")
        small = settings | {"grid": {"T_fws_set": 6, "s_tcs": 5, "V_fws_frac": 4}}
        conditions = vopt_conditions(weather, annual, cfg, settings)
        two = conditions.iloc[[0, 6]].reset_index(drop=True)  # a random hour and the hottest
        run_vopt(model, two, cfg, small, 1, paths)
        run_timing(two, 2, n_problems, paths["timing"])


if __name__ == "__main__":
    main()
