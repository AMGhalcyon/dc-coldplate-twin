"""Annual simulation of policies A and B with the physics model (SPEC §12; decisions.md D29).

Orchestration only, so it has no MATLAB twin. Every hour is a steady-state ``solve_rack`` call
(1 h per row, so MWh = Σ W / 1e6). One long table holds all runs: site × workload × set point,
plus the Phoenix run with T_amb shifted by ``bias.dT_amb_K``. It is solved in one ``generate`` call
so the worker processes stay busy.

Humidity (D28): each hour is solved once with ``RH_room_controlled`` (always a valid input).
``RH_room`` only enters C2, so C2 of the controlled scenario is the solver's own flag and C2 of the
uncontrolled scenario is the closed form T_tcs_sup < T_dew + ``dew_margin_K`` (SPEC §5.8).

A failed hour (runaway, out_of_property_range, not_converged) is never skipped: ``check_complete``
raises and no annual total is formed.
"""

import itertools
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from dcct.annual.findings import MWH_PER_WH, findings_markdown, markdown_table
from dcct.annual.weather import ANNUAL_CONFIG, WEATHER_DIR, csv_path, hour_of_day
from dcct.annual.workload import PROFILES, workload_profile
from dcct.data.generate import CHUNK_ROWS, generate
from dcct.data.io import file_sha256, provenance
from dcct.physics.solve_rack import (
    FAILED_STATUS,
    FLAGS,
    REQUIRED_INPUTS,
    solve_rack,
    solve_rack_batch,
)
from dcct.sensitivity.sobol import apply_parameters

SENSITIVITY_CONFIG = ANNUAL_CONFIG.with_name("annual_sensitivity.json")

RUN_KEYS = ["site", "workload", "setpoint", "biased"]
STRATA = ["site", "workload", "setpoint"]
PROVISIONAL_NOTE = ("**Provisional until the MATLAB spot check passes** "
                    "(`python scripts/run_annual.py --spot-check`).")
FLAGS_OTHER = tuple(f for f in FLAGS if f not in ("C2", "C3"))  # C2: two scenarios; C3: per class


# --- set points and the run table ------------------------------------------------------------

def set_points(cfg: dict, rack_cfg: dict) -> dict[str, float]:
    """T_fws_set of each solved set point [°C]: ``A`` and ``B_<W-class>`` (SPEC §12).

    Args:
        cfg: ``config/annual.json`` (``policies``).
        rack_cfg: ``reference_rack.json`` (``constraints.w_class_limits_C``).

    Returns:
        ``{"A": 18, "B_W32": 30, "B_W40": 38}`` for the shipped config [°C].
    """
    p, limits = cfg["policies"], rack_cfg["constraints"]["w_class_limits_C"]
    return {"A": p["T_fws_set_A_C"]} | {f"B_{w}": limits[w] + p["B_offset_K"]
                                        for w in p["w_classes"]}


def _run_table(site: str, wx: pd.DataFrame, workload: str, setpoint: str, T_fws_set_C: float,
               dT_amb_K: float, cfg: dict, rack_cfg: dict) -> pd.DataFrame:
    """One run: metadata columns and the ``solve_rack`` inputs, one row per hour."""
    p = cfg["policies"]
    return pd.DataFrame({
        "site": site, "workload": workload, "setpoint": setpoint, "biased": dT_amb_K != 0,
        "time_local": wx["time_local"], "T_dew_C": wx["T_dew_C"],
        "T_dew_controlled_C": wx["T_dew_controlled_C"],
        "u": workload_profile(workload, hour_of_day(wx), cfg),
        "T_amb": wx["T_amb"] + dT_amb_K, "RH_room": wx["RH_room_controlled"],
        "T_fws_set": T_fws_set_C, "s_tcs": p["s_tcs"], "V_fws_frac": p["V_fws_frac"],
        "R_tim_Kcm2W": rack_cfg["plate"]["R_tim_Kcm2W"], "phi_UA": rack_cfg["cdu"]["phi_UA"],
        "gpus_in_series": rack_cfg["gpus_in_series"]})


def plan_runs(weather_by_site: dict[str, pd.DataFrame], cfg: dict, rack_cfg: dict) -> pd.DataFrame:
    """All runs as one table: 18 baseline runs plus the bias runs of ``bias.site``.

    Args:
        weather_by_site: ``load_weather`` frame per site [°C, -].
        cfg: ``config/annual.json``.
        rack_cfg: ``reference_rack.json``.

    Returns:
        DataFrame, one row per run-hour: the ``RUN_KEYS``, ``time_local``, ``T_dew_C``,
        ``T_dew_controlled_C`` [°C] and the ``REQUIRED_INPUTS`` as float64 (u [-], T_amb [°C],
        RH_room [-] = controlled scenario, T_fws_set [°C], ...).
    """
    points, bias = set_points(cfg, rack_cfg), cfg["bias"]
    parts = []
    for site, wx in weather_by_site.items():
        shifts = [0.0, bias["dT_amb_K"]] if site == bias["site"] else [0.0]
        for workload, (setpoint, T_set), dT in itertools.product(PROFILES, points.items(),
                                                                 shifts):
            parts.append(_run_table(site, wx, workload, setpoint, T_set, dT, cfg, rack_cfg))
    plan = pd.concat(parts, ignore_index=True)
    return plan.astype({k: float for k in REQUIRED_INPUTS})


def solve_all(plan: pd.DataFrame, rack_cfg: dict, backend: str, workers: int
              ) -> tuple[pd.DataFrame, list[dict]]:
    """Solve every row of ``plan`` (``generate``, failed rows kept) and add the C2 scenarios.

    Args:
        plan: ``plan_runs`` output, optionally with each row's ``w_class`` (C3; else the
            default class) [-].
        rack_cfg: ``reference_rack.json`` (``constraints.dew_margin_K``).
        backend: ``"python"`` or ``"matlab"`` [-].
        workers: chunks solved at the same time [-].

    Returns:
        (hourly table: the plan columns, every ``solve_rack_batch`` column (``C2`` is the
        controlled scenario) and ``C2_uncontrolled`` [1 violated / 0 / NaN]; chunk log).
    """
    inputs = [*REQUIRED_INPUTS, *(["w_class"] if "w_class" in plan else [])]
    batch, chunks = generate(plan[inputs], backend, workers)
    meta = plan.drop(columns=inputs).reset_index(drop=True)
    out = pd.concat([meta, batch], axis=1)
    margin = rack_cfg["constraints"]["dew_margin_K"]
    out["C2_uncontrolled"] = ((out["T_tcs_sup"] < out["T_dew_C"] + margin).astype(float)
                              .where(out["T_tcs_sup"].notna()))
    return out, chunks


# --- completeness ----------------------------------------------------------------------------

def status_counts(hourly: pd.DataFrame) -> dict[str, dict[str, int]]:
    """Hours per solver status of each run: ``{"site/workload/setpoint/biased": {status: n}}``."""
    counts = hourly.groupby(RUN_KEYS + ["status"]).size()
    out: dict[str, dict[str, int]] = {}
    for (*key, status), n in counts.items():
        out.setdefault("/".join(str(k) for k in key), {})[str(status)] = int(n)
    return out


def check_complete(hourly: pd.DataFrame, n_hours: int) -> None:
    """Refuse a table in which any run has a failed or missing hour (owner, 2026-12-18).

    Args:
        hourly: ``solve_all`` output [-].
        n_hours: hours every run must have (8760) [-].

    Raises:
        RuntimeError: a run does not have ``n_hours`` rows, or any hour has ``status`` other
            than ``ok``; the message gives the counts per run and status and the first times.
    """
    sizes = hourly.groupby(RUN_KEYS).size()
    short = sizes[sizes != n_hours]
    failed = hourly[hourly["status"] != "ok"]
    if short.empty and failed.empty:
        return
    counts = failed.groupby(RUN_KEYS + ["status"]).size().to_dict()
    first = [str(t) for t in failed["time_local"].head(5)]
    raise RuntimeError(f"check_complete: {len(failed)} failed hours {counts}, first at {first}; "
                       f"runs without {n_hours} rows: {short.to_dict()}")


# --- annual table ----------------------------------------------------------------------------

def _strict_sum(values: pd.Series) -> float:
    """Sum that is NaN if any value is NaN (an annual total must cover every hour)."""
    return float(values.sum(skipna=False))


def _flag_hours(g: pd.DataFrame, limit_C: float) -> dict:
    """Hours with each constraint violated, C2 under both scenarios, C3 for the W-class limit
    [°C] against each hour's own set point (policy C's changes by the hour)."""
    c3 = g["T_fws_set"] > limit_C
    other = (g[list(FLAGS_OTHER)] == 1).any(axis=1) | c3
    return ({f"hours_{f}": int(_strict_sum(g[f])) for f in FLAGS_OTHER}
            | {"hours_C2_controlled": int(_strict_sum(g["C2"])),
               "hours_C2_uncontrolled": int(_strict_sum(g["C2_uncontrolled"])),
               "hours_C3": int(c3.sum()),
               "hours_any_controlled": int((other | (g["C2"] == 1)).sum()),
               "hours_any_uncontrolled": int((other | (g["C2_uncontrolled"] == 1)).sum())})


def _summary_row(g: pd.DataFrame, key: tuple, w_class: str, rack_cfg: dict) -> dict:
    """One annual row of one run under one W-class."""
    site, workload, setpoint = key
    T_set = float(g["T_fws_set"].mean())
    E_IT, E_cool = (_strict_sum(g[c]) * MWH_PER_WH for c in ("P_IT_W", "P_cool_W"))
    return ({"site": site, "workload": workload, "policy": setpoint.split("_")[0],
             "w_class": w_class, "T_fws_set_C": T_set, "hours": len(g),
             "E_IT_MWh": E_IT, "E_cool_MWh": E_cool, "E_total_MWh": E_IT + E_cool,
             "cost_usd": (E_IT + E_cool) * 1000 * rack_cfg["electricity_price_usd_per_kWh"],
             "free_cooling_hours": int((g["mode"] == "free").sum()),
             "T_j_max_C": float(g["T_j_max"].max())}
            | _flag_hours(g, rack_cfg["constraints"]["w_class_limits_C"][w_class])
            | {"pPUE_cool_mean_hourly": float(g["pPUE_cool"].mean()),
               "pPUE_cool_annual_energy": (E_IT + E_cool) / E_IT,
               "V_tcs_lpm_mean": float(g["V_tcs_lpm"].mean()),
               "V_tcs_lpm_min": float(g["V_tcs_lpm"].min()),
               "V_tcs_lpm_max": float(g["V_tcs_lpm"].max()),
               "s_tcs_mean": float(g["s_tcs"].mean())})


def annual_summary(hourly: pd.DataFrame, cfg: dict, rack_cfg: dict) -> pd.DataFrame:
    """Annual table: one row per site × workload × policy × W-class (baseline runs only).

    Policy A is one run reported under every W-class (C3 never binds at its set point); policies
    B and C are the runs of their own class. ``T_fws_set_C`` is the mean over the hours. Energies
    are MWh, cost is $ at ``electricity_price_usd_per_kWh``, flag columns are hours, V_tcs in
    L/min, ``E_IT_MWh`` is the annual P_IT (a difference between A and B under the same workload
    is the leakage effect, H2). ``pPUE_cool_mean_hourly`` is the mean of the hourly values;
    ``pPUE_cool_annual_energy`` is E_total / E_IT.

    Args:
        hourly: complete ``solve_all`` output [-].
        cfg: ``config/annual.json``.
        rack_cfg: ``reference_rack.json``.

    Returns:
        DataFrame sorted by site, workload, policy, W-class. ``repeat`` is true on the copies of a
        policy-A row under the later W-classes (same run, same numbers).

    Raises:
        ValueError: ``hourly`` has a failed hour (use ``check_complete`` first).
    """
    if (hourly["status"] != "ok").any():
        raise ValueError("annual_summary: failed hours present; run check_complete first")
    rows = []
    for key, g in hourly[~hourly["biased"]].groupby(STRATA, sort=False):
        policy, _, w_class = key[2].partition("_")
        classes = cfg["policies"]["w_classes"] if policy == "A" else [w_class]
        rows += [_summary_row(g, key, w, rack_cfg) | {"repeat": i > 0}
                 for i, w in enumerate(classes)]
    return (pd.DataFrame(rows).sort_values(["site", "workload", "policy", "w_class"])
            .reset_index(drop=True))


def bias_delta(hourly: pd.DataFrame) -> pd.DataFrame:
    """Annual cooling energy with and without the T_amb shift, per set point and workload.

    Args:
        hourly: complete ``solve_all`` output with the bias runs [-].

    Returns:
        DataFrame: ``site``, ``workload``, ``setpoint``, ``E_cool_base_MWh``,
        ``E_cool_biased_MWh``, ``dE_cool_MWh`` [MWh] and ``dE_cool_pct`` [%].
    """
    e = hourly.groupby(RUN_KEYS)["P_cool_W"].agg(_strict_sum) * MWH_PER_WH
    base, shifted = e.xs(False, level="biased"), e.xs(True, level="biased")
    out = pd.DataFrame({"E_cool_base_MWh": base.loc[shifted.index],
                        "E_cool_biased_MWh": shifted})
    out["dE_cool_MWh"] = out["E_cool_biased_MWh"] - out["E_cool_base_MWh"]
    out["dE_cool_pct"] = 100 * out["dE_cool_MWh"] / out["E_cool_base_MWh"]
    return out.reset_index()


# --- leakage sensitivity -----------------------------------------------------------------------

def _solve_with_cfg(table: pd.DataFrame, rack_cfg: dict, workers: int) -> pd.DataFrame:
    """``solve_rack_batch`` on every chunk of ``table`` with ``rack_cfg`` (``generate`` uses the
    default config only), ``workers`` chunks at a time."""
    chunks = [table.iloc[i:i + CHUNK_ROWS] for i in range(0, len(table), CHUNK_ROWS)]
    if workers == 1:
        return pd.concat([solve_rack_batch(c, rack_cfg) for c in chunks], ignore_index=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        parts = list(pool.map(solve_rack_batch, chunks, itertools.repeat(rack_cfg)))
    return pd.concat(parts, ignore_index=True)


def _site_setpoint_energies(g: pd.DataFrame) -> pd.DataFrame:
    """Annual energies [MWh], T_j_max [°C] and C1 hours per site × set point of solved hours."""
    grp = g.groupby(["site", "setpoint"])
    e = grp[["P_IT_W", "P_cool_W"]].agg(_strict_sum) * MWH_PER_WH
    return pd.DataFrame({"E_IT_MWh": e["P_IT_W"], "E_cool_MWh": e["P_cool_W"],
                         "E_total_MWh": e["P_IT_W"] + e["P_cool_W"],
                         "T_j_max_C": grp["T_j_max"].max(),
                         "hours_C1": grp["C1"].sum().astype(int)}).reset_index()


def leakage_sensitivity(hourly: pd.DataFrame, spec: dict, rack_cfg: dict, workers: int
                        ) -> pd.DataFrame:
    """Annual energies of the B set points with one leakage parameter changed at a time.

    The stored baseline hours of ``spec["workload"]`` and ``spec["setpoints"]`` are solved
    again with each variant's config key set to its value (leakage, E9: ``beta_perK`` β [1/K],
    ``f_leak`` [-]; every other parameter at its default). Failed hours stop the run.

    Args:
        hourly: complete ``solve_all`` output [-].
        spec: ``config/annual_sensitivity.json`` (``workload``, ``setpoints``, ``variants``) [-].
        rack_cfg: ``reference_rack.json``.
        workers: chunks solved at the same time [-].

    Returns:
        DataFrame, one row per variant (``default`` first) × site × set point: ``E_IT_MWh``,
        ``E_cool_MWh``, ``E_total_MWh`` [MWh], ``T_j_max_C`` [°C], ``hours_C1`` [h].

    Raises:
        RuntimeError: a variant has a failed hour (``check_complete``).
        KeyError: a variant names a config key that does not exist.
    """
    base = hourly[~hourly["biased"] & (hourly["workload"] == spec["workload"])
                  & hourly["setpoint"].isin(spec["setpoints"])].reset_index(drop=True)
    n_hours = int(base.groupby(RUN_KEYS).size().max())
    runs = {"default": base}
    for name, variant in spec["variants"].items():
        one_parameter = {"parameters": [{"key": variant["key"]}]}
        _, cfg_v = apply_parameters([variant["value"]], {}, one_parameter, rack_cfg)
        solved = _solve_with_cfg(base[list(REQUIRED_INPUTS)], cfg_v, workers)
        runs[name] = pd.concat([base[[*RUN_KEYS, "time_local"]], solved], axis=1)
        check_complete(runs[name], n_hours)
    return pd.concat([_site_setpoint_energies(g).assign(variant=name) for name, g in runs.items()]
                     )[["variant", "site", "setpoint", "E_IT_MWh", "E_cool_MWh", "E_total_MWh",
                        "T_j_max_C", "hours_C1"]].reset_index(drop=True)


# --- gate week, spot check ---------------------------------------------------------------------

def gate_weeks(weather_by_site: dict[str, pd.DataFrame], cfg: dict) -> dict[str, pd.Timestamp]:
    """Start (local midnight) of each site's gate week (``gate.weeks``: column and max or min).

    Args:
        weather_by_site: ``load_weather`` frame per site [-].
        cfg: ``config/annual.json`` (``gate``).

    Returns:
        ``{site: first hour of the window}``; the window is ``gate.window_h`` hours long.
    """
    n = cfg["gate"]["window_h"]
    starts = {}
    for site, wx in weather_by_site.items():
        column, pick = cfg["gate"]["weeks"][site]
        window_mean = wx[column].rolling(n).mean().shift(-(n - 1))  # window starting at row i
        candidates = window_mean[wx["time_local"].dt.hour == 0].dropna()
        row = candidates.idxmax() if pick == "max" else candidates.idxmin()
        starts[site] = wx["time_local"].iloc[row]
    return starts


def gate_plan(plan: pd.DataFrame, starts: dict[str, pd.Timestamp], cfg: dict) -> pd.DataFrame:
    """Baseline rows of ``plan`` inside each site's gate week."""
    span = pd.Timedelta(hours=cfg["gate"]["window_h"])
    inside = pd.Series(False, index=plan.index)
    for site, t0 in starts.items():
        in_week = (plan["time_local"] >= t0) & (plan["time_local"] < t0 + span)
        inside |= (plan["site"] == site) & in_week
    return plan[inside & ~plan["biased"]].reset_index(drop=True)


def _gate_solve(inputs: dict, rack_cfg: dict) -> dict:
    """One ``solve_rack`` call with the quantities the gate checks, or the failed status."""
    try:
        out = solve_rack(inputs, rack_cfg)
    except tuple(e for e, _, _ in FAILED_STATUS) as err:
        return {"status": next(s for e, s, _ in FAILED_STATUS if isinstance(err, e))}
    return ({"status": "ok", "mode": out["mode"], "kappa_max": out["kappa_max"],
             "V_tcs_lpm": out["V_tcs_lpm"], "T_j_max": out["T_j_max"],
             "residual_rel": max(out["energy_residuals_W"].values()) / out["P_IT_W"],
             "power_identity_rel": abs(out["P_total_W"] - out["P_IT_W"] - out["P_cool_W"])
             / out["P_total_W"]}
            | {f: float(out[f]) for f in FLAGS})


def run_gate(table: pd.DataFrame, rack_cfg: dict) -> pd.DataFrame:
    """Solve ``gate_plan`` rows one by one with ``solve_rack`` (batch rows lack V5 residuals)."""
    rows = [rec | _gate_solve({k: rec[k] for k in REQUIRED_INPUTS}, rack_cfg)
            for rec in table.to_dict("records")]
    return pd.DataFrame(rows)


def gate_failures(result: pd.DataFrame, cfg: dict) -> list[str]:
    """What the gate refuses: unsolved hours, V5 residual, κ >= 1 (V13), power identity.

    Args:
        result: ``run_gate`` output [-].
        cfg: ``config/annual.json`` (``gate.v5_rel``, ``gate.power_identity_rel``).

    Returns:
        One message per failed check; empty if the gate passes.
    """
    g, bad = cfg["gate"], []
    ok = result[result["status"] == "ok"]
    if len(ok) != len(result):
        failed = result["status"][result["status"] != "ok"]
        bad.append(f"{len(failed)} hours not solved: {failed.value_counts().to_dict()}")
    if ok.empty:  # no solved hour, so the other columns do not exist
        return bad
    checks = (("V5 residual / P_IT", ok["residual_rel"].max(), g["v5_rel"]),
              ("power identity", ok["power_identity_rel"].max(), g["power_identity_rel"]))
    bad += [f"{name}: max {v:.3g} >= {tol:.3g}" for name, v, tol in checks if not v < tol]
    if not (ok["kappa_max"] < 1).all():
        bad.append(f"V13: kappa_max >= 1 in {int((ok['kappa_max'] >= 1).sum())} hours")
    return bad


def gate_info(result: pd.DataFrame) -> pd.DataFrame:
    """For review, not checked: modes, flag hours and flow range per site × set point × workload.

    C3 is left out: the solver evaluates it at the default W-class (W32), so it is meaningless for
    a B_W40 run; the annual table computes C3 from the set point and each class's limit.
    """
    g = result[result["status"] == "ok"].groupby(STRATA)
    flags = [f for f in FLAGS if f != "C3"]
    return pd.concat([g["mode"].value_counts().unstack(fill_value=0), g[flags].sum(),
                      g["V_tcs_lpm"].agg(["min", "max"]).add_prefix("V_tcs_lpm_")], axis=1)


def spot_sample(hourly: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    """``n`` baseline hours stratified over site × workload × set point (not purely random).

    Every stratum gets ``n // k`` hours (k strata); ``n % k`` randomly chosen strata get one more.
    Hours are drawn without replacement.

    Args:
        hourly: complete ``solve_all`` output; bias runs are left out [-].
        n: rows wanted [-].
        seed: random seed [-].

    Returns:
        The chosen rows of ``hourly`` in table order (original index kept).
    """
    groups = list(hourly[~hourly["biased"]].groupby(STRATA, sort=True))
    rng = np.random.default_rng(seed)
    extra = set(rng.permutation(len(groups))[: n % len(groups)].tolist())
    picked = [rng.choice(g.index.to_numpy(), size=n // len(groups) + (i in extra), replace=False)
              for i, (_, g) in enumerate(groups)]
    return hourly.loc[np.sort(np.concatenate(picked))]


# --- files -------------------------------------------------------------------------------------

def report_table(table: pd.DataFrame) -> pd.DataFrame:
    """``annual_summary`` for the Markdown report: policy A once per site and workload.

    Policy A is one run, so its copies under the later W-classes are dropped and its ``w_class``
    is shown as "—" (the CSV keeps every copy, marked ``repeat``).

    Raises:
        ValueError: a copy differs from its first row in anything but ``w_class`` (then A depends
            on the W-class and must not be collapsed).
    """
    key, is_a = ["site", "workload"], table["policy"] == "A"
    cols = [c for c in table.columns if c not in (*key, "w_class", "repeat")]
    first = table[is_a & ~table["repeat"]].set_index(key)[cols]
    copies = table[is_a & table["repeat"]].set_index(key)[cols]
    if not first.loc[copies.index].equals(copies):
        raise ValueError("report_table: policy A differs between W-classes; not collapsed")
    shown = table[~table["repeat"]].drop(columns="repeat").copy()
    shown.loc[shown["policy"] == "A", "w_class"] = "—"
    return shown


def write_reports(hourly: pd.DataFrame, cfg: dict, rack_cfg: dict, version: int,
                  reports_dir: Path, *, provisional: bool,
                  sensitivity: pd.DataFrame | None = None) -> None:
    """Annual table (CSV and Markdown), findings and the bias table; rewritten after later steps.

    Args:
        hourly: complete ``solve_all`` output [-].
        cfg: ``config/annual.json``.
        rack_cfg: ``reference_rack.json``.
        version: annual run version [-].
        reports_dir: output folder [-].
        provisional: mark the report until the MATLAB spot check has passed [-].
        sensitivity: ``leakage_sensitivity`` output, or None if it was not run [-].
    """
    reports_dir.mkdir(parents=True, exist_ok=True)
    table = annual_summary(hourly, cfg, rack_cfg)
    table.to_csv(reports_dir / f"annual_v{version}.csv", index=False)
    head = (f"# Annual simulation, policies A and B (v{version})\n\n"
            "Model-estimated, under stated assumptions (SPEC §12); not a real-world saving.\n\n")
    note = PROVISIONAL_NOTE + "\n\n" if provisional else ""
    legend = ("Policy A (18 °C) is one run and does not depend on the W-class (no C3 hour under "
              "either), so it is shown once; the CSV keeps one row per class, the copy marked "
              "`repeat`.\n\n")
    body = markdown_table(report_table(table)) + "\n\n" + findings_markdown(table, hourly,
                                                                           sensitivity)
    (reports_dir / f"annual_v{version}.md").write_text(head + note + legend + body + "\n")
    bias = bias_delta(hourly)
    bias.to_csv(reports_dir / f"annual_bias_{cfg['bias']['site']}_v{version}.csv", index=False)


def annual_metadata(hourly: pd.DataFrame, cfg: dict, started: dict, *, version: int,
                    backend: str, workers: int, wall_s: float,
                    gate_starts: dict[str, pd.Timestamp],
                    weather_dir: Path = WEATHER_DIR) -> dict:
    """Sidecar of one annual run: provenance as D25/D28 and the run's checks.

    Args:
        hourly: complete ``solve_all`` output [-].
        cfg: ``config/annual.json``.
        started: ``provenance()`` taken before the run (git commit, ``git_dirty``, config hashes).
        version, backend, workers: run settings [-].
        wall_s: wall time of the solve [s].
        gate_starts: ``gate_weeks`` of this weather (the weeks the gate uses; the sidecar does not
            prove that the gate ran) [-].
        weather_dir: folder of the weather CSVs and sidecars [-].

    Returns:
        JSON-serialisable dict; ``provisional`` is true until the spot check passes.
    """
    sites = sorted(hourly["site"].unique())
    weather = {s: json.loads(csv_path(s, cfg, weather_dir).with_suffix(".json").read_text())
               ["csv_sha256"] for s in sites}
    return {"version": version, "rows": len(hourly), "backend": backend, "workers": workers,
            "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "provenance": started, "changed_during_run": provenance() != started,
            "annual_config_sha256": file_sha256(ANNUAL_CONFIG),
            "weather_csv_sha256": weather, "workload_seed": cfg["workload"]["seed"],
            "gate_weeks": {s: str(t) for s, t in gate_starts.items()},
            "status_counts": status_counts(hourly), "wall_s": wall_s,
            "provisional": True, "spot_check": None}
