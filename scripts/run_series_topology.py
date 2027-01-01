"""Series-topology study: one GPU per branch against two in series (SPEC §16 H4; decisions.md D47).

    python scripts/run_series_topology.py [--workers 8] [--matlab]

Solves both layouts over the pump speed at nine loads and water temperatures, compares them as
fixed in D47 and writes reports/series_topology_v1.csv. ``--matlab`` solves the same rows in MATLAB
and compares them (V6 rules).
"""

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np
import pandas as pd

from dcct.annual.weather import ANNUAL_CONFIG
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import (
    FLAGS,
    LPM_PER_M3S,
    REQUIRED_INPUTS,
    solve_rack,
    solve_rack_batch,
)
from dcct.viz.scene import plate_state
from run_annual import matlab_compare
from run_leakage_optimum import case_inputs

STUDY_CONFIG = REPO_ROOT / "config" / "series_topology.json"
TABLE_CSV = REPO_ROOT / "reports" / "series_topology_v1.csv"
CONDITION = ["u", "T_fws_set"]
SHOWN = ["gpus_in_series", "s_tcs", "V_tcs_lpm", "plate_lpm", "W_pump_tcs_W", "T_j_first",
         "T_j_max", "P_total_W"]
LAYOUTS = (1, 2)


def sweep_inputs(study: dict, cfg: dict) -> pd.DataFrame:
    """``solve_rack`` inputs of every point: layout × load × water temperature × pump speed.

    Args:
        study: ``series_topology.json`` (``T_amb_C``, ``T_fws_set_C`` [°C], ``u``,
            ``s_tcs_step`` [-]).
        cfg: full config.
    """
    low, high = cfg["constraints"]["s_tcs_range"]
    speeds = np.linspace(low, high, round((high - low) / study["s_tcs_step"]) + 1).round(6)
    water = np.array(study["T_fws_set_C"], dtype=float)
    points = pd.concat([case_inputs(u, study["T_amb_C"], water, cfg) for u in study["u"]])
    layouts = pd.DataFrame({"gpus_in_series": [float(n) for n in LAYOUTS]})
    return (points.drop(columns=["s_tcs", "gpus_in_series"]).merge(layouts, how="cross")
            .merge(pd.DataFrame({"s_tcs": speeds}), how="cross")[list(REQUIRED_INPUTS)])


def solve_chunk(table: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """``solve_rack_batch`` plus the flow through each GPU plate [L/min] and the first and last
    GPU's junction temperature on a branch [°C]; NaN where the solve failed."""
    solved, more = solve_rack_batch(table, cfg), []
    for inputs, status in zip(table.to_dict("records"), solved["status"], strict=True):
        if status != "ok":
            more.append(dict.fromkeys(("plate_lpm", "T_j_first", "T_j_last"), np.nan))
            continue
        out = solve_rack(inputs, cfg)
        # the layout goes into this copy only: in ``cfg`` it would resize the pump (D15)
        split = plate_state(out, inputs,
                            cfg | {"gpus_in_series": round(inputs["gpus_in_series"])})[2]
        more.append({"plate_lpm": split["V_gpu_branch_m3s"] * LPM_PER_M3S,
                     "T_j_first": out["T_j_C"][0], "T_j_last": out["T_j_C"][-1]})
    return pd.concat([solved, pd.DataFrame(more)], axis=1)


def _row(name: str, points: pd.DataFrame) -> dict:
    """The first of ``points`` as one row of the table; ``reached`` is False if there is none."""
    if points.empty:
        return {"comparison": name, "reached": False} | dict.fromkeys(SHOWN, np.nan)
    return {"comparison": name, "reached": True} | points.iloc[0][SHOWN].to_dict()


def compare(solved: pd.DataFrame, s_ref: float) -> pd.DataFrame:
    """The six rows of every condition (decisions.md D47, rule 2).

    Args:
        solved: ``solve_chunk`` output of both layouts.
        s_ref: pump speed of the reference, one GPU per branch [-].

    Returns:
        ``CONDITION``, ``comparison``, ``reached`` and ``SHOWN`` [L/min, W, °C, -].
    """
    rows = []
    for (u, T_fws_set), group in solved[solved["status"] == "ok"].groupby(CONDITION):
        one, two = (group[group["gpus_in_series"] == n].sort_values("s_tcs") for n in LAYOUTS)
        ref = one[np.isclose(one["s_tcs"], s_ref)]
        at = ref.iloc[0]
        found = [_row("reference", ref),
                 _row("same_speed", two[np.isclose(two["s_tcs"], s_ref)]),
                 _row("same_plate_flow", two[two["plate_lpm"] >= at["plate_lpm"] - 1e-9]),
                 _row("same_chip_temperature", two[two["T_j_max"] <= at["T_j_max"] + 1e-9])]
        for n, layout in zip(LAYOUTS, (one, two), strict=True):
            allowed = layout[(layout[list(FLAGS)] == 0).all(axis=1)]
            found.append(_row(f"lowest_total_{n}", allowed.sort_values("P_total_W")))
        for r, n in zip(found, (1, 2, 2, 2, 1, 2), strict=True):
            rows.append({"u": u, "T_fws_set": T_fws_set} | r | {"gpus_in_series": n})
    return pd.DataFrame(rows)


def verdict(table: pd.DataFrame, solved: pd.DataFrame) -> dict:
    """In how many conditions each part of H4 holds (decisions.md D47, rule 3).

    Returns:
        ``conditions``, ``a_saves_pump_power``, ``b_limited_by_second_gpu`` [-].
    """
    pump = table.pivot(index=CONDITION, columns="comparison", values="W_pump_tcs_W")
    two = solved[(solved["gpus_in_series"] == 2) & (solved["status"] == "ok")]
    second_hottest = ((two["T_j_last"] > two["T_j_first"])
                      & (two["T_j_last"] == two["T_j_max"])).groupby(
                          [two[c] for c in CONDITION]).all()
    more_power = ~(pump["same_chip_temperature"] <= pump["reference"])  # NaN: not reachable
    return {"conditions": len(pump),
            "a_saves_pump_power": int((pump["same_plate_flow"] < pump["reference"]).sum()),
            "b_limited_by_second_gpu": int((more_power & second_hottest).sum())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--matlab", action="store_true", help="also compare in MATLAB")
    args = parser.parse_args(argv)
    cfg, annual = load_config(), load_config(ANNUAL_CONFIG)
    inputs = sweep_inputs(load_config(STUDY_CONFIG), cfg)
    start = time.perf_counter()
    chunks = [inputs.iloc[k::args.workers * 4].reset_index(drop=True)
              for k in range(args.workers * 4)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        solved = pd.concat(pool.map(partial(solve_chunk, cfg=cfg), chunks), ignore_index=True)
    print(f"{len(solved)} solves in {time.perf_counter() - start:.0f} s, "
          f"status {solved['status'].value_counts().to_dict()}")
    table = compare(solved, annual["policies"]["s_tcs"])
    table.to_csv(TABLE_CSV, index=False, lineterminator="\n")
    print(f"wrote {TABLE_CSV}\n{table.round(2).to_string(index=False)}\n{verdict(table, solved)}")
    if not args.matlab:
        return 0
    extra = ["plate_lpm", "T_j_first", "T_j_last"]
    _, failures, worst, passed = matlab_compare(solved.drop(columns=extra), args.workers,
                                                annual["spot_check"]["scaled_error_max"])
    print(f"MATLAB: {len(solved)} rows, worst scaled error {worst:.3g}, passed {passed}")
    if not passed:
        print(failures.head(20).to_string())
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
