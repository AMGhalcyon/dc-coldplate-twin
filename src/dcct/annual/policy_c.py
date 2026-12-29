"""Policy C: the optimized setting in every hour of the year (SPEC §12; decisions.md D40, D41).

Orchestration only, so no MATLAB twin. The hours are those of policies A and B. They are optimized
in one chunk per site × workload × W-class; a finished chunk is one file, reused only under the
same key (commit, config and weather hashes, hours per chunk). The chosen settings are then solved
again with each row's W-class. An hour is clean only if both solves agree and no limit is broken,
C2 from the room dew point (D28), never from the solver's RH_room flag. While any hour is not
clean no annual total is written (D40).
"""

import hashlib
import json
import os
import time
from collections.abc import Callable
from math import nan
from pathlib import Path

import numpy as np
import pandas as pd

from dcct.annual.findings import chiller_table, markdown_table
from dcct.annual.simulate import _run_table, annual_summary, report_table, solve_all
from dcct.annual.weather import ANNUAL_CONFIG, WEATHER_DIR, csv_path
from dcct.annual.workload import PROFILES
from dcct.data.io import file_sha256, provenance
from dcct.optimize.operational import DECISION, OPTIMIZE_CONFIG
from dcct.physics.config import REPO_ROOT
from dcct.physics.solve_rack import REQUIRED_INPUTS
from dcct.surrogate.train import SURROGATE_CONFIG, load_surrogate_config

CONFIG_FILES = (ANNUAL_CONFIG, OPTIMIZE_CONFIG, SURROGATE_CONFIG,
                REPO_ROOT / "config" / "surrogate_final.json")  # beside provenance()'s four
CHUNK_KEYS = ["site", "workload", "w_class"]
HOUR_KEYS = ["site", "workload", "time_local"]
AUDITED = ("P_total_W", "T_j_max", "T_tcs_sup", "T_tcs_ret", "V_tcs_lpm", "Re_max")
SOLVER_FLAGS = ("C1", "C3", "C4", "C5", "C6", "C7")  # C2 is taken from C2_uncontrolled
OPTIMIZER_COLUMNS = ("status", "fallback", "T_amb_outside_dataset", "z", "n_rejected",
                     "slsqp_used", "violations", "history", "seconds", "P_total_W",
                     "P_total_surrogate_W")
RH_ROOM_COLUMNS = ["hours_C2_controlled", "hours_any_controlled"]  # solver's RH_room flag
SAME_P_TOTAL_REL = 1e-9
LISTED_ROWS = 20
REPLACE_TRIES = 6  # waits 1, 2, 4, 8, 16 s


# --- the hours and their chunks ---------------------------------------------------------------

def hour_table(weather_by_site: dict[str, pd.DataFrame], cfg: dict, rack_cfg: dict
               ) -> pd.DataFrame:
    """Every hour of policy C: one chunk per site × workload × W-class.

    Args:
        weather_by_site: ``load_weather`` frame per site [°C, -].
        cfg: ``config/annual.json``.
        rack_cfg: ``reference_rack.json``.

    Returns:
        The columns of ``plan_runs`` (u [-], T_amb, T_dew_C [°C], RH_room [-] of the controlled
        scenario, ...) and ``w_class``; ``setpoint`` is ``C_<w_class>``. The ``DECISION`` columns
        are NaN until the optimizer chooses them.
    """
    parts = [_run_table(site, wx, workload, f"C_{w}", nan, 0.0, cfg, rack_cfg)
             .assign(w_class=w, s_tcs=nan, V_fws_frac=nan)
             for site, wx in weather_by_site.items()
             for workload in PROFILES
             for w in cfg["policies"]["w_classes"]]
    return pd.concat(parts, ignore_index=True).astype({k: float for k in REQUIRED_INPUTS})


def trial_hours(table: pd.DataFrame, n: int) -> pd.DataFrame:
    """``n`` hours of every chunk, evenly spread over the year.

    Picked from the full table, so each hour keeps the load it has in the full run.

    Raises:
        ValueError: ``n`` is below 1 or above the hours of a chunk.
    """
    parts = []
    for _, g in table.groupby(CHUNK_KEYS, sort=False):
        if not 1 <= n <= len(g):
            raise ValueError(f"trial_hours: need 1 <= n <= {len(g)}, got {n}")
        parts.append(g.iloc[np.linspace(0, len(g) - 1, n).round().astype(int)])
    return pd.concat(parts, ignore_index=True)


def run_provenance() -> dict:
    """``provenance()`` with the hashes of every config policy C reads."""
    run = provenance()
    return run | {"sha256": run["sha256"] | {p.name: file_sha256(p) for p in CONFIG_FILES}}


def weather_hashes(cfg: dict, weather_dir: Path = WEATHER_DIR) -> dict[str, str]:
    """``csv_sha256`` of every site's weather sidecar (the CSVs are not in git)."""
    return {site: json.loads(csv_path(site, cfg, weather_dir).with_suffix(".json").read_text())
            ["csv_sha256"] for site in cfg["sites"]}


def chunk_key(run: dict, weather_sha: dict, hours: int | None) -> str:
    """Name of the chunk folder: commit, dirty flag, config and weather hashes, hours per chunk.

    Args:
        run: ``run_provenance()`` (``git_commit``, ``git_dirty``, ``sha256``) [-].
        weather_sha: ``weather_hashes`` [-].
        hours: hours per chunk of a trial, None for every hour [-].
    """
    what = json.dumps([run["git_commit"], run["git_dirty"], run["sha256"], weather_sha, hours],
                      sort_keys=True)  # dirty: its chunks must never serve a clean run
    return hashlib.sha256(what.encode()).hexdigest()[:16]


def _replace(source: Path, target: Path) -> None:
    """``os.replace``, tried again while another program (OneDrive sync) holds the file."""
    for attempt in range(REPLACE_TRIES - 1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(2 ** attempt)
    os.replace(source, target)


def solve_chunks(table: pd.DataFrame, folder: Path, solve: Callable[[list[dict]], list[dict]],
                 *, reuse: bool) -> pd.DataFrame:
    """Optimize every chunk of ``table``, one file per finished chunk.

    Args:
        table: ``hour_table`` rows [-].
        folder: the folder of this ``chunk_key`` [-].
        solve: records of one chunk -> one result record each, in order [-].
        reuse: read a finished chunk instead of solving it (never on a dirty tree) [-].

    Returns:
        The result records of all chunks, in the row order of ``table``.

    Raises:
        RuntimeError: a stored chunk has another number of rows.
    """
    folder.mkdir(parents=True, exist_ok=True)
    groups = list(table.groupby(CHUNK_KEYS, sort=False))
    start, parts = time.perf_counter(), []
    for i, (key, rows) in enumerate(groups, 1):
        path = folder / f"{'_'.join(key)}.parquet"
        chunk_start = time.perf_counter()
        reused = reuse and path.exists()
        if reused:
            part = pd.read_parquet(path)
            if len(part) != len(rows):
                raise RuntimeError(f"{path}: {len(part)} rows, the chunk has {len(rows)}")
        else:
            part = pd.DataFrame(solve(rows.to_dict("records")))
            partial = path.with_suffix(".parquet.tmp")
            part.to_parquet(partial, index=False)
            _replace(partial, path)  # a file under the final name is complete
        now = time.perf_counter()
        print(f"chunk {i}/{len(groups)} {path.stem}: {'reused' if reused else 'solved'}, "
              f"{part['status'].value_counts().to_dict()}, {now - chunk_start:.0f} s, "
              f"elapsed {now - start:.0f} s", flush=True)
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


# --- the second solve --------------------------------------------------------------------------

def broken(hourly: pd.DataFrame) -> pd.Series:
    """Why each hour is not clean; "" for a clean one.

    Clean: the optimizer's status is ``verified``, the second solve is ``ok`` with the same
    P_total (relative 1e-9), C1 and C3 to C7 hold by the solver's flags and C2 holds from the
    room dew point (``C2_uncontrolled``).
    """
    flags = hourly[list(SOLVER_FLAGS)].assign(C2=hourly["C2_uncontrolled"])
    names = sorted(flags.columns)
    over = flags[names].to_numpy() != 0
    reason = pd.Series([", ".join(n for n, x in zip(names, row, strict=True) if x)
                        for row in over], index=hourly.index)
    same = np.isclose(hourly["P_total_W"], hourly["opt_P_total_W"], rtol=SAME_P_TOTAL_REL, atol=0)
    reason = reason.mask(~same, "P_total differs")
    reason = reason.mask(hourly["status"] != "ok", "second solve: " + hourly["status"].astype(str))
    return reason.mask(hourly["opt_status"] != "verified",
                       "optimizer: " + hourly["opt_status"].astype(str))


def assemble(table: pd.DataFrame, chosen: pd.DataFrame, rack_cfg: dict,
             predict: Callable[[pd.DataFrame], pd.DataFrame], workers: int) -> pd.DataFrame:
    """Solve every chosen setting again and add the optimizer's record and the surrogate.

    Args:
        table: ``hour_table`` rows.
        chosen: ``solve_chunks`` of the same rows.
        rack_cfg: ``reference_rack.json``.
        predict: ``solve_rack`` inputs -> surrogate outputs (``AUDITED`` but P_total) [-].
        workers: chunks solved at the same time [-].

    Returns:
        ``solve_all`` output of the chosen settings, ``opt_status``, ``opt_P_total_W`` [W] and the
        other ``OPTIMIZER_COLUMNS``, ``sur_<quantity>`` and ``clean`` [bool].

    Raises:
        ValueError: ``chosen`` is not row for row of ``table``.
    """
    keys = [*HOUR_KEYS, "w_class"]
    if len(table) != len(chosen) or not all(
            np.array_equal(table[k].to_numpy(), chosen[k].to_numpy()) for k in keys):
        raise ValueError("assemble: the chosen settings are not those of these hours")
    plan = table.assign(**{k: chosen[k].to_numpy(float) for k in DECISION})
    solved, _ = solve_all(plan, rack_cfg, "python", workers)
    record = chosen[list(OPTIMIZER_COLUMNS)].rename(
        columns={"status": "opt_status", "P_total_W": "opt_P_total_W"}).reset_index(drop=True)
    predicted = predict(plan[list(REQUIRED_INPUTS)])
    surrogate = pd.DataFrame({f"sur_{k}": predicted[k].to_numpy() for k in AUDITED[1:]})
    out = pd.concat([solved, record, surrogate], axis=1)
    return out.assign(clean=broken(out) == "")


# --- the repair of unverified hours (D41) ------------------------------------------------------

def _outcome(row: pd.Series) -> dict:
    """The optimizer's result of one assembled hour, as plain values for the sidecar."""
    return ({"status": row["opt_status"], "violations": json.loads(row["violations"])}
            | {k: float(row[k]) for k in ("z", *DECISION, "T_j_max", "P_total_W")})


def repair_hours(hourly: pd.DataFrame, table: pd.DataFrame,
                 solve: Callable[[list[dict]], list[dict]],
                 second: Callable[[pd.DataFrame, pd.DataFrame], pd.DataFrame]
                 ) -> tuple[pd.DataFrame, list[dict]]:
    """Optimize only the unverified hours again; every other row stays as stored.

    Args:
        hourly: the stored ``assemble`` output [-].
        table: ``hour_table`` of the same year [-].
        solve: records -> result records, with a higher ``max_z_steps`` [-].
        second: ``assemble`` of (rows, chosen) [-].

    Returns:
        The repaired dataset and one record per hour: ``HOUR_KEYS``, ``w_class``, ``old`` and
        ``new`` (status, z [-], setting [°C, -, -], violations, T_j_max [°C], P_total_W [W]).

    Raises:
        RuntimeError: there is nothing to repair, the new search does not begin with the stored
            one (something besides the cap changed) or a repaired hour is not clean.
    """
    keys = [*HOUR_KEYS, "w_class"]
    bad = hourly.index[hourly["opt_status"] != "verified"]
    if not len(bad):
        raise RuntimeError("repair: every hour is verified already")
    rows = hourly.loc[bad, keys].merge(table, on=keys, how="left")[list(table.columns)]
    chosen = pd.DataFrame(solve(rows.to_dict("records")))
    for i, history in zip(bad, chosen["history"], strict=True):
        old = json.loads(hourly.at[i, "history"])
        if json.loads(history)[: len(old)] != old:
            raise RuntimeError(f"repair: {hourly.at[i, 'time_local']} followed another search "
                               "than the stored one")
    fixed = second(rows, chosen).set_axis(bad)
    if not fixed["clean"].all():
        raise RuntimeError(f"repair: not clean: {broken(fixed).tolist()}")
    out = pd.concat([hourly.drop(index=bad), fixed[list(hourly.columns)]]).sort_index()
    records = [{**{k: str(hourly.at[i, k]) for k in keys},
                "old": _outcome(hourly.loc[i]), "new": _outcome(fixed.loc[i])} for i in bad]
    return out.astype(hourly.dtypes.to_dict()), records


# --- tables ------------------------------------------------------------------------------------

def _baseline(hourly_c: pd.DataFrame, hourly_ab: pd.DataFrame) -> pd.DataFrame:
    """The A and B rows of the hours policy C ran; refuses a baseline that lacks any."""
    ab = hourly_ab[~hourly_ab["biased"]]
    base = ab.merge(hourly_c[HOUR_KEYS].drop_duplicates(), on=HOUR_KEYS)
    have = base.groupby(["site", "workload", "setpoint"]).size()
    for (site, workload, w), g in hourly_c.groupby(CHUNK_KEYS):
        for setpoint in ("A", f"B_{w}"):
            if have.get((site, workload, setpoint), 0) != len(g):
                raise ValueError(f"the baseline lacks hours of {site} {workload} {setpoint}")
    return base


def annual_table(hourly_c: pd.DataFrame, hourly_ab: pd.DataFrame, cfg: dict, rack_cfg: dict
                 ) -> pd.DataFrame:
    """``annual_summary`` of A, B and C over the hours of ``hourly_c``, C2 by dew point only.

    Args:
        hourly_c: clean ``assemble`` output [-].
        hourly_ab: ``solve_all`` output of policies A and B [-].
        cfg: ``config/annual.json``.
        rack_cfg: ``reference_rack.json``.
    """
    both = pd.concat([_baseline(hourly_c, hourly_ab), hourly_c], ignore_index=True)
    return annual_summary(both, cfg, rack_cfg).drop(columns=RH_ROOM_COLUMNS)


def savings_table(table: pd.DataFrame) -> pd.DataFrame:
    """Policy C against A and against B of the same W-class [MWh, %, $].

    Args:
        table: ``annual_table`` output.

    Returns:
        One row per site × workload × class × baseline; ``baseline_hours_over_a_limit`` [h] counts
        the baseline's hours with any limit broken (C2 by dew point).
    """
    t = table.set_index(["site", "workload", "policy", "w_class"])
    rows = []
    for site, workload, policy, w in t.index:
        if policy != "C":
            continue
        c = t.loc[(site, workload, "C", w)]
        for name in ("A", "B"):
            b = t.loc[(site, workload, name, w)]
            saving = b["E_total_MWh"] - c["E_total_MWh"]
            rows.append({"site": site, "workload": workload, "w_class": w, "baseline": name,
                         "E_total_C_MWh": c["E_total_MWh"],
                         "E_total_baseline_MWh": b["E_total_MWh"], "saving_MWh": saving,
                         "saving_pct": 100 * saving / b["E_total_MWh"],
                         "saving_usd": b["cost_usd"] - c["cost_usd"],
                         "baseline_hours_over_a_limit": int(b["hours_any_uncontrolled"]),
                         "baseline_hours_C1": int(b["hours_C1"]),
                         "baseline_hours_C2": int(b["hours_C2_uncontrolled"])})
    return pd.DataFrame(rows)


def audit_table(hourly_c: pd.DataFrame) -> pd.DataFrame:
    """Surrogate minus solver over all hours, T_amb inside and outside the dataset range apart.

    Args:
        hourly_c: ``assemble`` output.

    Returns:
        One row per quantity (units as in ``solve_rack``) × group: ``n``, ``mean`` (signed) and
        the ``p50_abs``, ``p95_abs``, ``p99_abs``, ``max_abs`` of the absolute difference.
    """
    outside = hourly_c["T_amb_outside_dataset"].astype(bool)
    rows = []
    for name in AUDITED:
        column = "P_total_surrogate_W" if name == "P_total_W" else f"sur_{name}"
        difference = hourly_c[column] - hourly_c[name]
        for label, mask in (("T_amb inside", ~outside), ("T_amb outside", outside)):
            e = difference[mask]
            a = e.abs()
            rows.append({"quantity": name, "hours": label, "n": len(e), "mean": e.mean(),
                         "p50_abs": a.median(), "p95_abs": a.quantile(0.95),
                         "p99_abs": a.quantile(0.99), "max_abs": a.max()})
    return pd.DataFrame(rows)


# --- reports -----------------------------------------------------------------------------------

def _not_clean_report(hourly_c: pd.DataFrame, reason: pd.Series, reports_dir: Path,
                      version: int) -> str:
    bad = hourly_c[reason != ""].assign(reason=reason[reason != ""])
    listed = bad[[*CHUNK_KEYS, "time_local", "reason", "z", "violations", "history"]]
    name = f"policy_c_v{version}_not_clean.csv"
    listed.to_csv(reports_dir / name, index=False)
    counts = listed.groupby([*CHUNK_KEYS, "reason"]).size().rename("hours").reset_index()
    return "\n\n".join([
        f"**{len(bad)} of {len(hourly_c)} problems are not clean. No annual total is published "
        "until the owner decides (D40).**", markdown_table(counts),
        f"All of them, with excess and history: `{name}`. The first {LISTED_ROWS}:",
        markdown_table(listed.head(LISTED_ROWS))])


def _limit_lines(table: pd.DataFrame) -> list[str]:
    fixed = table[(table["policy"] != "C") & ~table["repeat"]
                  & (table["hours_any_uncontrolled"] > 0)]
    return [f"- {r.policy}{'' if r.policy == 'A' else ' ' + r.w_class}, {r.site} {r.workload}: "
            f"C1 {r.hours_C1} h, C2 {r.hours_C2_uncontrolled} h" for r in fixed.itertuples()]


def _h3_text(savings: pd.DataFrame) -> str:
    cases = savings[(savings["site"] == "phoenix") & (savings["baseline"] == "B")]
    less = int((cases["saving_MWh"] > 0).sum())
    each = "; ".join(f"{r.workload} {r.w_class} {r.saving_MWh:+.1f} MWh ({r.saving_pct:+.2f} %)"
                     for r in cases.itertuples())
    return (f"H3 (SPEC §16): at Phoenix, C uses less total energy than B of the same class in "
            f"{less} of {len(cases)} cases. Saving of C: {each}. SPEC sets no threshold for "
            "\"measurable\", so the numbers are given without one.")


def _repair_text(repair: dict, n: int) -> str:
    """The result under the rule fixed before the run, and what was changed after it (D41)."""
    hours = repair["hours"]
    one = len(hours) == 1
    excess = ", ".join(f"{value:.4f}{' K' if name in ('C1', 'C2') else ''} over ({name})"
                       for h in hours for name, value in h["old"]["violations"].items())
    shown = {"z": 3, "T_fws_set": 4, "s_tcs": 6, "V_fws_frac": 6, "T_j_max": 4, "P_total_W": 3}
    rows = pd.DataFrame(
        [{"site": h["site"], "workload": h["workload"], "w_class": h["w_class"],
          "time_local": h["time_local"], "search": label, "status": h[label]["status"]}
         | {k: f"{h[label][k]:.{digits}f}" for k, digits in shown.items()}
         for h in hours for label in ("old", "new")])
    return "\n\n".join([
        "## The result under the rule fixed before the run",
        f"Under that rule (D40: at most {repair['max_z_steps_before']} margin steps), "
        f"{n - len(hours):,} of {n:,} hours were verified; {'one was' if one else 'the rest were'} "
        f"{excess}, and the owner raised the cap from {repair['max_z_steps_before']} to "
        f"{repair['max_z_steps']} for {'that hour' if one else 'those hours'} after seeing the "
        "result (D41). Only then does every hour meet every limit.", markdown_table(rows)])


def _event_lines(hourly_c: pd.DataFrame, repaired: bool) -> str:
    z0 = load_surrogate_config()["z"]
    return "\n".join([
        f"- Problems: {len(hourly_c)}, all clean"
        + (" after the repair above." if repaired else "."),
        f"- With a rejected setting: {int((hourly_c['n_rejected'] > 0).sum())} "
        f"({int(hourly_c['n_rejected'].sum())} rejections); z above {z0}: "
        f"{int((hourly_c['z'] > z0).sum())}.",
        "- Fallbacks (no grid point met the margins, solver accepted): "
        f"{int(hourly_c['fallback'].sum())}.",
        f"- T_amb outside the dataset range: {int(hourly_c['T_amb_outside_dataset'].sum())}."])


def _clean_report(hourly_c: pd.DataFrame, hourly_ab: pd.DataFrame, cfg: dict, rack_cfg: dict,
                  reports_dir: Path, version: int, repair: dict | None) -> str:
    table = annual_table(hourly_c, hourly_ab, cfg, rack_cfg)
    savings, audit = savings_table(table), audit_table(hourly_c)
    table.to_csv(reports_dir / f"policy_c_v{version}.csv", index=False)
    savings.to_csv(reports_dir / f"policy_c_savings_v{version}.csv", index=False)
    audit.to_csv(reports_dir / f"policy_c_audit_v{version}.csv", index=False)
    chillers = chiller_table(pd.concat([_baseline(hourly_c, hourly_ab), hourly_c],
                                       ignore_index=True))
    over = _limit_lines(table)
    return "\n\n".join([
        *([_repair_text(repair, len(hourly_c))] if repair else []),
        "## Annual table", markdown_table(report_table(table)),
        "## Savings of the optimized policy", markdown_table(savings),
        ("After the repair above, C" if repair else "C")
        + " has no hour over any limit. The fixed policies below do, so a saving against them "
        "compares with a policy that does not meet the same limits:",
        "\n".join(over) if over else "- none",
        "## Chiller hours and chiller energy", markdown_table(chillers),
        _h3_text(savings),
        "## Surrogate against solver, every hour (SPEC §12 asks for 5 %)", markdown_table(audit),
        "## Optimizer events", _event_lines(hourly_c, bool(repair))])


def write_reports(hourly_c: pd.DataFrame, hourly_ab: pd.DataFrame, cfg: dict, rack_cfg: dict,
                  version: int, reports_dir: Path, *, provisional: bool,
                  repair: dict | None = None) -> bool:
    """``policy_c_v{version}.md`` and its CSVs; totals only if every hour is clean (D40).

    Args:
        hourly_c: ``assemble`` output [-].
        hourly_ab: ``solve_all`` output of policies A and B [-].
        cfg: ``config/annual.json``.
        rack_cfg: ``reference_rack.json``.
        version: dataset version [-].
        reports_dir: output folder [-].
        provisional: mark the report until the MATLAB spot check has passed [-].
        repair: the sidecar's ``repair`` record of a repaired version, else None [-].

    Returns:
        True if the totals were written.
    """
    reports_dir.mkdir(parents=True, exist_ok=True)
    reason = broken(hourly_c)
    clean = bool((reason == "").all())
    head = [f"# Annual simulation, policy C (v{version})",
            "Model-estimated, under stated assumptions (SPEC §12); not a real-world saving. C2 is "
            "evaluated from the room dew point (the outdoor dew point, D28), not from RH_room."]
    if provisional:
        head.append("**Provisional until the MATLAB spot check passes** "
                    "(`python scripts/run_policy_c.py --spot-check`).")
    # Never leave files of an earlier report of this version that now say otherwise.
    for name in ([f"policy_c_v{version}_not_clean.csv"] if clean else
                 [f"policy_c{part}_v{version}.csv" for part in ("", "_savings", "_audit")]):
        (reports_dir / name).unlink(missing_ok=True)
    body = (_clean_report(hourly_c, hourly_ab, cfg, rack_cfg, reports_dir, version, repair)
            if clean
            else _not_clean_report(hourly_c, reason, reports_dir, version))
    (reports_dir / f"policy_c_v{version}.md").write_text("\n\n".join([*head, body]) + "\n",
                                                         encoding="utf-8")
    return clean


def check_comparable(meta_ab: dict, run: dict, weather_sha: dict) -> None:
    """Refuse to compare with A and B runs made from other weather or configs.

    Args:
        meta_ab: the A/B sidecar.
        run: ``run_provenance()`` of the policy C run.
        weather_sha: ``weather_hashes`` of the policy C run.

    Raises:
        ValueError: a weather or config hash differs.
    """
    recorded = meta_ab["provenance"]["sha256"] | {"annual.json": meta_ab["annual_config_sha256"]}
    differ = [name for name, digest in recorded.items() if run["sha256"].get(name) != digest]
    if meta_ab["weather_csv_sha256"] != weather_sha:
        differ.append("weather")
    if differ:
        raise ValueError(f"the A/B dataset was made with other inputs: {', '.join(differ)}")
