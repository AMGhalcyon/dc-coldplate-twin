"""Findings text of the annual report (SPEC §12; decisions.md D29), computed from the results.

Every number in the text comes from the annual table or the hourly results, so the report cannot
drift from them. A sentence that explains a mechanism is written only where the data in the same
section supports it (for example, the C1 hours are checked to be exactly the hours above a load).
Units: energies in MWh, T in °C or K, u dimensionless, hours in h.
"""

import numpy as np
import pandas as pd

MWH_PER_WH = 1e-6  # one hour per row: MWh = Σ W · 1 h / 1e6
H1_QUOTE = "warm-water operation (W32/W40) removes most chiller hours in Dublin and Ashburn"
H1_SITES = ("dublin", "ashburn")  # the sites H1 names (SPEC §16)
H1_MOST = 0.5  # "most" is read as more than this share of policy A's chiller hours removed


def markdown_table(df: pd.DataFrame) -> str:
    """GitHub-flavoured table of ``df`` (floats to 4 significant digits)."""
    def cell(v) -> str:
        return f"{v:.4g}" if isinstance(v, float) else str(v)
    lines = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |"
              for row in df.itertuples(index=False)]
    return "\n".join(lines)


def _pct(change: float, base: float) -> str:
    return f"{100 * change / base:+.1f} %"


def _across_sites(table: pd.DataFrame, column: str) -> float:
    """Largest difference of ``column`` between sites, over all workload × policy × class rows."""
    by_row = table.groupby(["workload", "policy", "w_class"])[column]
    return float((by_row.max() - by_row.min()).max())


def _cases(t: pd.DataFrame) -> list[tuple[str, str]]:
    """Sorted (site, workload) pairs of an annual table indexed by site, workload, policy, class."""
    return sorted({(s, w) for s, w, _, _ in t.index})


# --- 1: warm-water step and leakage ---------------------------------------------------------------

def _step_table(t: pd.DataFrame) -> pd.DataFrame:
    """Change of annual energies A -> B_W32 -> B_W40 per site and workload [MWh, %]."""
    rows = []
    for site, workload in _cases(t):
        a, w32, w40 = (t.loc[(site, workload, p, c)]
                       for p, c in (("A", "W32"), ("B", "W32"), ("B", "W40")))
        net = w40["E_total_MWh"] - w32["E_total_MWh"]
        rows.append({
            "site": site, "workload": workload,
            "dE_IT_A_to_W32_MWh": w32["E_IT_MWh"] - a["E_IT_MWh"],
            "dE_IT_A_to_W40_MWh": w40["E_IT_MWh"] - a["E_IT_MWh"],
            "dE_IT_W32_to_W40_MWh": w40["E_IT_MWh"] - w32["E_IT_MWh"],
            "dE_cool_W32_to_W40_MWh": w40["E_cool_MWh"] - w32["E_cool_MWh"],
            "dE_total_W32_to_W40_MWh": net,
            "dE_total_W32_to_W40_pct": 100 * net / w32["E_total_MWh"],
            "free_cooling_hours_W32": int(w32["free_cooling_hours"]),
            "lower_total": "W40" if net < 0 else "W32"})
    return pd.DataFrame(rows)


def _leakage_lines(t: pd.DataFrame, step: pd.DataFrame, same: bool) -> list[str]:
    lines = []
    for workload, g in step.groupby("workload"):
        r = g.iloc[0]
        a_it = t.loc[(r["site"], workload, "A", "W32"), "E_IT_MWh"]
        lines.append(
            f"- **Leakage, {workload}:** E_IT rises {r['dE_IT_A_to_W32_MWh']:+.1f} MWh "
            f"({_pct(r['dE_IT_A_to_W32_MWh'], a_it)}) from A to B_W32 and "
            f"{r['dE_IT_A_to_W40_MWh']:+.1f} MWh ({_pct(r['dE_IT_A_to_W40_MWh'], a_it)}) from A "
            f"to B_W40; the step W32 to W40 alone is {r['dE_IT_W32_to_W40_MWh']:+.1f} MWh"
            + (", the same at every site." if same else ", site-dependent (see table)."))
    return lines


def _leakage_section(table: pd.DataFrame) -> str:
    t = table.set_index(["site", "workload", "policy", "w_class"])
    step = _step_table(t)
    training = step[step["workload"] == "training"].sort_values("dE_total_W32_to_W40_pct",
                                                                ascending=False)
    free = training.sort_values("free_cooling_hours_W32", ascending=False).iloc[0]
    w32 = t.loc[(free["site"], "training", "B", "W32")]
    saved, added = -free["dE_cool_W32_to_W40_MWh"], free["dE_IT_W32_to_W40_MWh"]
    return "\n".join([
        "### 1. W32 against W40: cooling saved against leakage added (H2)", "",
        markdown_table(step), "",
        *_leakage_lines(t, step, _across_sites(table, "E_IT_MWh") < 1e-6),
        "- **Net W32 to W40, training:** " + "; ".join(
            f"{r.site} {r.dE_total_W32_to_W40_MWh:+.1f} MWh ({r.dE_total_W32_to_W40_pct:+.1f} %)"
            for r in training.itertuples()) + ". A positive value means W40 uses more in total.",
        f"- **Where it is cool, W40 has little cooling left to save:** at {free['site']} B_W32 "
        f"already free-cools {free['free_cooling_hours_W32']} of {int(w32['hours'])} h and uses "
        f"{w32['E_cool_MWh']:.1f} MWh of cooling, so W40 saves at most that ({saved:.1f} MWh), "
        f"{'less' if saved < added else 'more'} than the {added:.1f} MWh of leakage it adds on "
        "the IT side. Where the chiller still runs at W32 the saving is larger (table above)."])


# --- 2: pPUE ----------------------------------------------------------------------------------

def _pue_section(table: pd.DataFrame) -> str:
    t = table.set_index(["site", "workload", "policy", "w_class"])
    cases, lines = _cases(t), []
    for site, workload in cases:
        w32, w40 = t.loc[(site, workload, "B", "W32")], t.loc[(site, workload, "B", "W40")]
        by_pue = "W40" if w40["pPUE_cool_annual_energy"] < w32["pPUE_cool_annual_energy"] else "W32"
        by_energy = "W40" if w40["E_total_MWh"] < w32["E_total_MWh"] else "W32"
        if by_pue != by_energy:
            pick, other = (w40, w32) if by_pue == "W40" else (w32, w40)
            lines.append(
                f"  - {site} {workload}: pPUE favours {by_pue} "
                f"({pick['pPUE_cool_annual_energy']:.3f} against "
                f"{other['pPUE_cool_annual_energy']:.3f}), but {by_energy} uses "
                f"{abs(w40['E_total_MWh'] - w32['E_total_MWh']):.1f} MWh less in total.")
    return "\n".join([
        "### 2. pPUE alone would pick the wrong set point", "",
        "pPUE_cool = (E_IT + E_cool) / E_IT. The leakage that a warmer set point adds is part of "
        "E_IT, so it sits in the denominator: pPUE can fall while the total energy rises. "
        f"B_W32 against B_W40 (annual-energy pPUE): the two measures disagree in {len(lines)} of "
        f"{len(cases)} cases.", *lines])


# --- 3: constant across sites, C1 ---------------------------------------------------------------

def _c1_lines(b: pd.DataFrame) -> list[str]:
    lines = []
    for (workload, setpoint), g in b.groupby(["workload", "setpoint"]):
        hit = g[g["C1"] == 1]
        if hit.empty:
            continue
        sites = hit.groupby("site").size()
        threshold = float(hit["u"].min())
        exact = bool(((g["u"] >= threshold) == (g["C1"] == 1)).all())
        share = 100 * sites.iloc[0] / int(g.groupby("site").size().iloc[0])
        lines.append(
            f"- **C1, {setpoint} {workload}:** " + ", ".join(f"{n} h at {s}"
                                                           for s, n in sites.items())
            + f" ({share:.1f} % of the year); T_j,max up to {hit['T_j_max'].max():.2f} °C. "
            + (f"These are exactly the hours with u ≥ {threshold:.3f} (the top of the {workload} "
               "profile), so C1 is a load effect, not a weather effect."
               if exact else f"They start at u = {threshold:.3f} but are not only a load effect.")
            + " SPEC's zero-violation rule applies to policy C only; here C1 is a result.")
    return lines


def _constant_section(table: pd.DataFrame, b: pd.DataFrame) -> str:
    return "\n".join([
        "### 3. T_j,max and E_IT do not depend on the site; C1 at W40", "",
        f"- Largest difference between sites: T_j,max {_across_sites(table, 'T_j_max_C'):.3g} K, "
        f"E_IT {_across_sites(table, 'E_IT_MWh'):.3g} MWh. The plant holds the facility-water "
        "supply at the set point (T_fws_sup = T_fws_set: CDU bypass and chiller trim, D20), so "
        "the weather reaches the cooling power but not the chips.", *_c1_lines(b)])


# --- 4: C2 in policy A --------------------------------------------------------------------------

def _hours_by_site(a: pd.DataFrame, flag: str) -> str:
    """``site: workload hours, ...`` of the policy-A hours with ``flag`` set."""
    hours = a.groupby(["site", "workload"])[flag].sum().astype(int)
    return "; ".join(f"{site}: " + ", ".join(f"{w} {n}" for w, n in g.droplevel("site").items())
                     for site, g in hours.groupby("site"))


def _c2_section(table: pd.DataFrame, b: pd.DataFrame) -> str:
    a = b[b["setpoint"] == "A"]
    lines = ["### 4. C2 binds only in policy A; controlled: only at low load, uncontrolled: at "
             "all loads", "",
             f"- **Controlled humidity, hours:** {_hours_by_site(a, 'C2')}."]
    hours = a.groupby(["site", "workload"])["C2"].sum()
    runs = list(hours[hours > 0].index)
    if runs:
        same_runs = a.set_index(["site", "workload"]).loc[runs]
        c2, approach = same_runs[same_runs["C2"] == 1], a["T_tcs_sup"] - a["T_fws_set"]
        lines.append(
            f"- In those C2 hours the mean load is u = {c2['u'].mean():.2f} (at most "
            f"{c2['u'].max():.2f}) against {same_runs['u'].mean():.2f} over the year in the same "
            "runs. At low load the CDU approach T_tcs_sup − T_fws_set shrinks "
            f"({approach[a['u'] <= 0.5].mean():.1f} K at u ≤ 0.5, "
            f"{approach[a['u'] > 0.9].mean():.1f} K at u > 0.9), so T_tcs_sup falls toward the "
            "room dew point + 2 K.")
    free = a[a["C2_uncontrolled"] == 1]
    bt = table[table["policy"] == "B"]
    span = (f" The room dew point is not capped, so these hours are not tied to low load: they "
            f"span u = {free['u'].min():.2f} to {free['u'].max():.2f}." if len(free) else "")
    lines.append(
        f"- **Uncontrolled humidity, hours:** {_hours_by_site(a, 'C2_uncontrolled')}.{span}")
    lines.append(
        f"- Policy B has {int(bt['hours_C2_controlled'].sum())} C2 hours (controlled) and "
        f"{int(bt['hours_C2_uncontrolled'].sum())} (uncontrolled).")
    return "\n".join(lines)


# --- 5: bias run ---------------------------------------------------------------------------------

def _saving_text(x: pd.DataFrame, lo: str) -> str:
    """Saving A − ``lo`` without and with the shift, as ``a → b MWh (+p %)``."""
    base, shifted = (x.loc["A", flag] - x.loc[lo, flag] for flag in (False, True))
    return f"{base:.1f} → {shifted:.1f} MWh ({_pct(shifted - base, base)})"


def _bias_section(hourly: pd.DataFrame) -> str:
    biased = hourly[hourly["biased"]]
    if biased.empty:
        return ""
    site, keys = biased["site"].iloc[0], ["workload", "setpoint", "time_local"]
    base = hourly[(hourly["site"] == site) & ~hourly["biased"]].set_index(keys)
    shifted = biased.set_index(keys)
    dT = float((shifted["T_amb"] - base.loc[shifted.index, "T_amb"]).mean())
    e = (hourly[hourly["site"] == site].groupby(["workload", "setpoint", "biased"])
         [["P_cool_W", "P_total_W"]].sum() * MWH_PER_WH)
    cool, total = e["P_cool_W"].unstack("biased"), e["P_total_W"].unstack("biased")
    change = 100 * (cool[True] - cool[False]) / cool[False]
    lines = [f"### 5. {site.capitalize()} with T_amb +{dT:.1f} K (ERA5 cold bias, D28)", "",
             f"- Annual cooling energy rises by {change.min():.1f} to {change.max():.1f} % (all "
             "set points and workloads); the IT energy does not move, as the weather does not "
             "reach the chips."]
    for workload in sorted({w for w, _ in total.index}):
        t, order = total.loc[workload], {}
        for flag in (False, True):
            order[flag] = " < ".join(t[flag].sort_values().index)
        lines.append(
            f"- **{workload}:** saving A − B_W32 in cooling energy "
            f"{_saving_text(cool.loc[workload], 'B_W32')}, in total energy "
            f"{_saving_text(t, 'B_W32')}; "
            f"order of the set points by total energy {order[False]} "
            + ("without and with the shift: unchanged." if order[False] == order[True]
               else f"without the shift, {order[True]} with it: CHANGED."))
    return "\n".join(lines)


# --- 6: leakage sensitivity -----------------------------------------------------------------------

def sensitivity_table(sens: pd.DataFrame) -> pd.DataFrame:
    """B_W32 against B_W40 per leakage variant and site, and whether the winner changed.

    Args:
        sens: ``leakage_sensitivity`` output [-].

    Returns:
        DataFrame: ``E_total`` of both set points [MWh], their difference (higher set point minus
        lower) [MWh, %], T_j,max [°C] and C1 hours of the higher set point, ``lower_total`` and
        ``flips`` (the winner differs from the default variant's at that site).
    """
    low, high = sorted(sens["setpoint"].unique())
    w = sens.pivot(index=["variant", "site"], columns="setpoint", values="E_total_MWh")
    hot = sens[sens["setpoint"] == high].set_index(["variant", "site"])
    out = pd.DataFrame({f"E_total_{low}_MWh": w[low], f"E_total_{high}_MWh": w[high],
                        "diff_MWh": w[high] - w[low], "diff_pct": 100 * (w[high] - w[low]) / w[low],
                        f"T_j_max_{high}_C": hot["T_j_max_C"], f"hours_C1_{high}": hot["hours_C1"]})
    out["lower_total"] = np.where(out["diff_MWh"] < 0, high, low)
    default = out.xs("default", level="variant")["lower_total"]
    out["flips"] = out["lower_total"].to_numpy() != default.loc[
        out.index.get_level_values("site")].to_numpy()
    out = out.reset_index().assign(_other=lambda d: d["variant"] != "default")
    return out.sort_values(["site", "_other", "variant"]).drop(columns="_other").reset_index(
        drop=True)


def _sensitivity_section(sens: pd.DataFrame | None) -> str:
    head = "### 6. Leakage sensitivity of the W32 against W40 ranking (training workload)"
    if sens is None:
        return (head + "\n\nNot run (`python scripts/run_annual.py --version N "
                "--leakage-sensitivity`).")
    table = sensitivity_table(sens)
    flipped = table[table["flips"]]
    verdict = ("No ranking flips in any variant." if flipped.empty else
               "Rankings that flip against the default: " + "; ".join(
                   f"{r.site} {r.variant} ({r.lower_total} lower)" for r in flipped.itertuples())
               + ".")
    winners = [f"{site}: " + "; ".join(
        f"{setpoint} lower under {', '.join(g.loc[g['lower_total'] == setpoint, 'variant'])}"
        for setpoint in sorted(g["lower_total"].unique()))
        for site, g in table.groupby("site")]
    steady = [site for site, g in table.groupby("site") if g["lower_total"].nunique() == 1]
    varies = [site for site, g in table.groupby("site") if g["lower_total"].nunique() > 1]
    return "\n".join([
        head, "",
        "One leakage parameter at a time moved to the top and to the bottom of its range (D27); "
        "everything else at its default. `diff` is the higher set point minus the lower one, so "
        "a negative value "
        "means the higher set point uses less.", "", markdown_table(table), "", f"- {verdict}",
        "- **Lower total energy, by site:** " + ". ".join(winners) + ".",
        f"- Same set point wins in every variant: {', '.join(steady) or 'none'}. The winner "
        f"depends on the leakage parameters: {', '.join(varies) or 'none'}."])


# --- 7: chiller hours and energy (H1) -------------------------------------------------------------

def chiller_table(hourly: pd.DataFrame) -> pd.DataFrame:
    """Chiller hours and chiller energy of every baseline run, and their change against policy A.

    A chiller hour is any hour not in ``free`` mode (``partial`` or ``chiller``).

    Args:
        hourly: complete ``solve_all`` output; the bias runs are left out [-].

    Returns:
        DataFrame, one row per site × workload × set point: ``chiller_hours`` [h],
        ``chiller_MWh`` [MWh] and ``chiller_hours_vs_A_pct``, ``chiller_MWh_vs_A_pct`` [%] (0 for A;
        NaN or inf where policy A has none).
    """
    b = hourly[~hourly["biased"]].assign(_chiller=lambda d: d["mode"] != "free")
    g = b.groupby(["site", "workload", "setpoint"])
    out = pd.DataFrame({"chiller_hours": g["_chiller"].sum().astype(int),
                        "chiller_MWh": g["W_chiller_W"].sum() * MWH_PER_WH}).reset_index()
    ref = out[out["setpoint"] == "A"].set_index(["site", "workload"])
    key = pd.MultiIndex.from_frame(out[["site", "workload"]])
    for column in ("chiller_hours", "chiller_MWh"):
        out[f"{column}_vs_A_pct"] = 100 * (out[column] / ref[column].reindex(key).set_axis(
            out.index) - 1)
    return out


def _chiller_section(hourly: pd.DataFrame) -> str:
    table = chiller_table(hourly)
    cases = table[table["site"].isin(H1_SITES) & table["setpoint"].str.startswith("B")]
    removed = -cases["chiller_hours_vs_A_pct"] / 100
    failed = cases[~(removed > H1_MOST)]
    verdict = (f"- **H1 as written in SPEC:** \"{H1_QUOTE}\". Read as: more than "
               f"{100 * H1_MOST:.0f} % of policy A's chiller hours removed. It holds in "
               f"{len(cases) - len(failed)} of {len(cases)} cases (Dublin and Ashburn, both "
               "workloads, B_W32 and B_W40).")
    if len(failed):
        verdict += " Does not hold: " + "; ".join(
            f"{r.site} {r.workload} {r.setpoint} ({-r.chiller_hours_vs_A_pct:.1f} % of policy A's "
            "chiller hours removed)" for r in failed.itertuples()) + "."
    return "\n".join([
        "### 7. Chiller hours and chiller energy (H1)", "",
        "A chiller hour is any hour not in free-cooling mode (partial or chiller). Phoenix is "
        "listed but is not part of H1.", "", markdown_table(table), "", verdict])


def findings_markdown(table: pd.DataFrame, hourly: pd.DataFrame,
                      sensitivity: pd.DataFrame | None = None) -> str:
    """The findings sections of the annual report, with every number computed.

    Args:
        table: ``annual_summary`` output (with ``repeat``) [-].
        hourly: complete ``solve_all`` output, bias runs included [-].
        sensitivity: ``leakage_sensitivity`` output, or None [-].

    Returns:
        Markdown: warm-water step and leakage, pPUE, site independence and C1, C2, the bias run,
        the leakage sensitivity and the chiller hours (H1).
    """
    b = hourly[~hourly["biased"]]
    sections = [_leakage_section(table), _pue_section(table), _constant_section(table, b),
                _c2_section(table, b), _bias_section(hourly), _sensitivity_section(sensitivity),
                _chiller_section(hourly)]
    return "## Findings (model-estimated)\n\n" + "\n\n".join(s for s in sections if s)
