"""The best fixed setting of a year and the split of policy C's saving over B (decisions.md D41).

Added after the policy C results were seen, and tuned with full-year hindsight: one T_fws_set,
s_tcs and V_fws_frac per site × workload × W-class with the lowest annual P_total and no hour over
C1–C7. The surrogate is searched, then ``solve_rack`` solves every hour of the chosen setting and
z rises while it rejects one. Orchestration only, so no MATLAB twin.
"""

from collections.abc import Callable
from math import nan
from pathlib import Path

import numpy as np
import pandas as pd

from dcct.annual.findings import markdown_table
from dcct.annual.policy_c import CHUNK_KEYS, RH_ROOM_COLUMNS, _baseline
from dcct.annual.simulate import annual_summary
from dcct.optimize.operational import (
    DECISION,
    _slsqp,
    box,
    condition,
    grid_points,
    load_optimize_config,
    margins,
)
from dcct.physics.config import REPO_ROOT
from dcct.surrogate.checks import Candidate, predict_candidate

BEST_FIXED_CONFIG = REPO_ROOT / "config" / "best_fixed.json"
HOUR_INPUTS = ("u", "T_amb", "R_tim_Kcm2W", "phi_UA", "gpus_in_series")
EXTREMES = (("u", "argmax"), ("T_dew_C", "argmax"), ("T_amb", "argmax"), ("T_amb", "argmin"))
SOLVER_LIMITS = ("C1", "C2", "C3", "C4", "C5", "C6", "C7")
BLOCK_ROWS = 100_000  # rows per surrogate call (memory only)


# --- the search --------------------------------------------------------------------------------

def sample_hours(hours: pd.DataFrame, n: int) -> np.ndarray:
    """Positions of ``n`` evenly spaced hours and of the extreme ones, sorted [-]."""
    spaced = np.linspace(0, len(hours) - 1, min(n, len(hours))).round().astype(int)
    extremes = [getattr(hours[name].to_numpy(), how)() for name, how in EXTREMES]
    return np.unique(np.concatenate([spaced, extremes]))


def _year(model: Candidate, points: np.ndarray, hours: pd.DataFrame, z: float, cfg: dict,
          settings: dict) -> tuple[np.ndarray, np.ndarray]:
    """Every setting over every hour of ``hours``.

    Args:
        points: settings, shape (points, 3) in the order of ``DECISION`` [°C, -, -].

    Returns:
        (sum of P_total over the hours [W], worst margin of each limit over the hours, shape
        (points, limits)); inf where an hour has no prediction.
    """
    n = len(hours)
    block = max(1, BLOCK_ROWS // n)
    totals, worst = [], []
    for start in range(0, len(points), block):
        x = points[start:start + block]
        inputs = pd.DataFrame(
            {name: np.tile(hours[name].to_numpy(), len(x)) for name in HOUR_INPUTS}
            | {name: np.repeat(x[:, i], n) for i, name in enumerate(DECISION)})
        pred = predict_candidate(model, inputs)
        T_dew_C = np.tile(hours["T_dew_C"].to_numpy(float), len(x))
        g = margins(pred, T_dew_C, z, settings["sigma"], cfg).to_numpy().reshape(len(x), n, -1)
        P_W = pred["P_total_W"].to_numpy(float).reshape(len(x), n)
        missing = ~np.isfinite(P_W)
        totals.append(np.where(missing, np.inf, P_W).sum(axis=1))
        worst.append(np.where(missing[:, :, None], np.inf, g).max(axis=1))
    return np.concatenate(totals), np.vstack(worst)


def search(model: Candidate, hours: pd.DataFrame, w_class: str, z: float, cfg: dict,
           settings: dict, fixed: dict) -> dict:
    """The setting with the lowest surrogate P_total of the year that meets every margin in every
    hour: a grid, shortlisted on sampled hours, then one SLSQP run (D41).

    Args:
        model: the final surrogate (D39).
        hours: every hour of one case: ``HOUR_INPUTS`` and ``T_dew_C`` [-, °C].
        w_class: the case's facility water class (C3, the top of T_fws_set).
        z: margin [-].
        cfg: full config.
        settings: ``load_optimize_config()``.
        fixed: ``config/best_fixed.json``.

    Returns:
        dict: ``feasible``; if it is, ``x`` (``DECISION``) [°C, -, -], ``P_total_mean_W``
        (surrogate, mean over the hours) [W], ``slsqp_used`` and ``shortlist_rank`` (place of
        the grid point in the order of the sampled hours, 1 = first) [-].
    """
    lo, hi = box(condition(0.0, 0.0, 0.0, w_class, cfg), cfg, settings)
    points = grid_points(lo, hi, settings)
    sample = hours.iloc[sample_hours(hours, fixed["sample_hours"])]
    P_sample, g_sample = _year(model, points, sample, z, cfg, settings)
    order = np.flatnonzero((g_sample <= 0).all(axis=1))  # a sampled hour is one of the year's
    order = order[np.argsort(P_sample[order], kind="stable")]
    for start in range(0, len(order), fixed["shortlist"]):
        batch = order[start:start + fixed["shortlist"]]
        P_year, g_year = _year(model, points[batch], hours, z, cfg, settings)
        good = (g_year <= 0).all(axis=1)
        if good.any():
            break
    else:
        return {"feasible": False}
    j = int(np.where(good, P_year, np.inf).argmin())

    def mean_and_worst(x):  # the mean, so SLSQP's tolerance means what it does for one hour
        P, g = _year(model, np.atleast_2d(x), hours, z, cfg, settings)
        return P / len(hours), g

    x_grid, P_grid_W = points[batch[j]], P_year[j] / len(hours)
    x_end = _slsqp(mean_and_worst, x_grid, lo, hi, settings["slsqp"])
    P_end_W, g_end = mean_and_worst(x_end)
    used = bool((g_end <= 0).all() and P_end_W[0] < P_grid_W)
    return {"feasible": True, "x": x_end if used else x_grid,
            "P_total_mean_W": float(P_end_W[0] if used else P_grid_W), "slsqp_used": used,
            "shortlist_rank": start + j + 1}


# --- the solver's verdict ----------------------------------------------------------------------

def hours_over(solved: pd.DataFrame) -> dict[str, int]:
    """Hours with a failed solve or a broken limit, C2 from the room dew point; {} if none."""
    failed = solved["status"] != "ok"
    ok = solved[~failed]
    counts = {"failed_solve": int(failed.sum())} | {
        name: int((ok["C2_uncontrolled" if name == "C2" else name] != 0).sum())
        for name in SOLVER_LIMITS}
    return {name: n for name, n in counts.items() if n}


def best_fixed_case(model: Candidate, hours: pd.DataFrame, w_class: str, cfg: dict,
                    settings: dict, fixed: dict,
                    solve: Callable[[pd.DataFrame], pd.DataFrame]
                    ) -> tuple[dict, pd.DataFrame | None]:
    """Search, solve every hour, and raise z while the solver rejects an hour (D41).

    Args:
        hours: ``hour_table`` rows of one case.
        solve: rows with their setting -> ``solve_all`` output of them.

    Returns:
        (record: ``status`` ``verified`` or ``failed``, ``z``, ``history`` of every step
        ({z, x, broken}) and, if verified, the setting and ``search``'s other results; the solved
        hours, None if the case failed).
    """
    history, z = [], settings["z0"]
    for step in range(settings["max_z_steps"] + 1):
        z = settings["z0"] + step * settings["z_step"]
        found = search(model, hours, w_class, z, cfg, settings, fixed)
        if not found["feasible"]:
            history.append({"z": z, "x": None, "broken": None})
            break
        setting = dict(zip(DECISION, map(float, found["x"]), strict=True))
        solved = solve(hours.assign(**setting))
        broken = hours_over(solved)
        history.append({"z": z, "x": list(setting.values()), "broken": broken})
        if not broken:
            kept = ("P_total_mean_W", "slsqp_used", "shortlist_rank")
            return ({"status": "verified", "z": z, "history": history} | setting
                    | {k: found[k] for k in kept}, solved)
    return {"status": "failed", "z": z, "history": history}, None


# --- tables and the report ---------------------------------------------------------------------

def split_table(table: pd.DataFrame) -> pd.DataFrame:
    """C's saving over B of the same class as (B − F) + (F − C) [MWh, % of B].

    Args:
        table: ``annual_summary`` rows of B, F (best fixed) and C. A case without an F row has
            a saving but no split.
    """
    t = table.set_index(["site", "workload", "w_class", "policy"])
    rows = []
    for case in [key[:3] for key in t.index if key[3] == "C"]:
        b, c = t.loc[(*case, "B")], t.loc[(*case, "C")]
        E_B, E_C = b["E_total_MWh"], c["E_total_MWh"]
        E_F = t.loc[(*case, "F"), "E_total_MWh"] if (*case, "F") in t.index else nan
        rows.append(dict(zip(CHUNK_KEYS, case, strict=True)) | {
            "E_B_MWh": E_B, "E_F_MWh": E_F, "E_C_MWh": E_C, "saving_MWh": E_B - E_C,
            "saving_pct": 100 * (E_B - E_C) / E_B, "from_fixed_MWh": E_B - E_F,
            "from_fixed_pct": 100 * (E_B - E_F) / E_B, "from_hourly_MWh": E_F - E_C,
            "from_hourly_pct": 100 * (E_F - E_C) / E_B,
            "B_hours_over_a_limit": int(b["hours_any_uncontrolled"])})
    return pd.DataFrame(rows)


def share_table(hourly: pd.DataFrame, fixed: dict) -> pd.DataFrame:
    """Per case, the share of hours near the junction limit and at the lowest T_fws_set [%]."""
    lowest_C = load_optimize_config()["bounds"]["T_fws_set"][0]
    near = f"pct_above_{fixed['near_limit_T_j_C']}"
    flags = hourly.assign(**{
        near: 100.0 * (hourly["T_j_max"] > fixed["near_limit_T_j_C"]),
        "pct_at_lower_bound": 100.0 * (hourly["T_fws_set"] <= lowest_C + fixed["at_bound_K"])})
    return flags.groupby(CHUNK_KEYS)[[near, "pct_at_lower_bound"]].mean().reset_index()


def _settings_table(cases: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([
        {k: case[k] for k in (*CHUNK_KEYS, "status")}
        | {k: case.get(k, nan) for k in (*DECISION, "z", "shortlist_rank", "slsqp_used")}
        | {"steps": len(case["history"])} for case in cases])


def _limit_texts(hourly_c: pd.DataFrame, table: pd.DataFrame, fixed: dict) -> list[str]:
    shares = share_table(hourly_c, fixed)
    worst = shares.loc[shares["pct_at_lower_bound"].idxmax()]
    E_IT = table.set_index(["site", "workload", "policy", "w_class"])["E_IT_MWh"]
    more = sorted({f"{s} {w} {c}" for s, w, policy, c in E_IT.index
                   if policy == "C" and E_IT[(s, w, "C", c)] > E_IT[(s, w, "B", "W32")]})
    return [
        "## Hours near the junction limit and at the lowest set point (policy C)",
        markdown_table(shares),
        "C's IT energy is higher than B W32's only in: " + (", ".join(more) or "no case") + ".",
        "## Limitations",
        "\n".join([
            f"- Many of C's cold hours sit at the lower bound of T_fws_set: up to "
            f"{worst['pct_at_lower_bound']:.0f} % of a case's hours ({worst['site']}). The bound "
            "is the dataset's, so what lies below it is not known.",
            "- C's settings, and the fixed ones here, were chosen and checked at the default "
            "leakage; at other leakage they are not verified."])]


def write_reports(hourly_c: pd.DataFrame, hourly_f: pd.DataFrame, hourly_ab: pd.DataFrame,
                  cases: list[dict], cfg: dict, rack_cfg: dict, fixed: dict, version: int,
                  reports_dir: Path, *, provisional: bool) -> None:
    """``best_fixed_v{version}.csv`` (the split) and ``.md``.

    Args:
        hourly_c: clean policy C hours.
        hourly_f: solved hours of the verified cases, setpoint ``F_<w_class>``.
        hourly_ab: policies A and B.
        cases: one ``best_fixed_case`` record per case, with ``CHUNK_KEYS``.
        provisional: mark the report until the MATLAB spot check has passed [-].
    """
    both = pd.concat([_baseline(hourly_c, hourly_ab), hourly_c, hourly_f], ignore_index=True)
    table = annual_summary(both, cfg, rack_cfg).drop(columns=RH_ROOM_COLUMNS)
    split = split_table(table)
    reports_dir.mkdir(parents=True, exist_ok=True)
    split.to_csv(reports_dir / f"best_fixed_v{version}.csv", index=False)
    failed = [f"{c['site']} {c['workload']} {c['w_class']}" for c in cases
              if c["status"] != "verified"]
    head = [f"# Best fixed setting and the split of policy C's saving (v{version})",
            "**Added after the policy C results were seen (D41).** Each setting is tuned with "
            "full-year hindsight: one T_fws_set, s_tcs and V_fws_frac for the whole year, the "
            "lowest annual P_total with no hour over C1–C7. Model-estimated; not a real-world "
            "saving. Totals are solve_rack's."]
    if provisional:
        head.append("**Provisional until the MATLAB spot check passes.**")
    if failed:
        head.append(f"**No split is published for {', '.join(failed)}: no fixed setting was "
                    "verified. The owner decides (D41).**")
    body = ["## The settings", markdown_table(_settings_table(cases)),
            "## C's saving over B: better fixed setting + hourly control",
            "B − C = (B − F) + (F − C), F the best fixed setting; percentages of B's total. Where "
            "B has hours over a limit, B is not a like-for-like comparison.",
            markdown_table(split), *_limit_texts(hourly_c, table, fixed)]
    (reports_dir / f"best_fixed_v{version}.md").write_text("\n\n".join([*head, *body]) + "\n",
                                                           encoding="utf-8")
