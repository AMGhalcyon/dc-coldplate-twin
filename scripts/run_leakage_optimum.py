"""Leakage-optimum study: total power against the FWS set point (SPEC §2 item 4, §16 H2;
decisions.md D42).

    python scripts/run_leakage_optimum.py [--workers 8] [--matlab]   # solve, write, draw
    python scripts/run_leakage_optimum.py --figure                   # redraw from the CSVs

One ``solve_rack`` curve per case (load, outdoor air, leakage variant) over ``T_fws_set``, with
policy B's flows. Writes reports/leakage_optimum_v1.csv (one row per case), the default-leakage
curves in reports/leakage_optimum_curves_v1.csv and reports/figures/leakage_optimum.png.
``--matlab`` also solves the four plotted curves in MATLAB and compares them (V6 rules).
Any failed solve stops the run.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from dcct.annual.simulate import SENSITIVITY_CONFIG  # noqa: E402
from dcct.annual.weather import ANNUAL_CONFIG  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.solve_rack import REQUIRED_INPUTS, solve_rack_batch  # noqa: E402
from dcct.sensitivity.sobol import apply_parameters  # noqa: E402
from run_annual import matlab_compare  # noqa: E402

STUDY_CONFIG = REPO_ROOT / "config" / "leakage_optimum.json"
BOUNDS_CONFIG = REPO_ROOT / "config" / "sampling_bounds.json"
SUMMARY_CSV = REPO_ROOT / "reports" / "leakage_optimum_v1.csv"
CURVES_CSV = REPO_ROOT / "reports" / "leakage_optimum_curves_v1.csv"
FIG_PATH = REPO_ROOT / "reports" / "figures" / "leakage_optimum.png"
KEYS = ["case", "u", "T_amb"]
PARTS = ("P_IT_W", "W_pump_tcs_W", "W_pump_fws_W", "W_fan_W", "W_chiller_W")
ALLOWED_FLAGS = ("C1", "C2", "C4", "C5", "C6", "C7")  # C3 (W-class) is not applied, D42
CURVE_COLUMNS = ["u", "T_amb", "T_fws_set", "mode", "T_j_max", *PARTS, "P_total_W",
                 *ALLOWED_FLAGS]
INK, MUTED, GRID = "#191919", "#666666", "#e5e5e5"
RAMP = ("#84b9f3", "#519ced", "#2370cd", "#0f4a96")  # outdoor air, cool to hot (ordinal)
PART_COLORS = {"leakage (IT)": "#f47230", "fans": "#257de0", "chiller": "#00b894",
               "pumps": "#8a8a8a", "total": INK}
W_PER_KW = 1000.0
# label places, set by eye and checked by the tests: optimum labels as (x, y) points from the dot
# and alignment (default: centred below it); the chip-limit label and "chiller" in data units
OPTIMUM_LABELS = {20: (-8, 17, "left"), 30: (42, 22, "right")}
LIMIT_LABEL_DX_K, LIMIT_LABEL_KW = 2.85, 116.0  # right edge from the marker; centre height
CHILLER_LABEL_KW = -0.3


# --- cases and solves -------------------------------------------------------------------------

def study_cases(study: dict, sensitivity: dict) -> list[dict]:
    """Every curve of the study: ``case`` name, ``u`` [-], ``T_amb`` [°C] and the leakage config
    ``key`` and ``value`` it changes (None for the default) [1/K or -]."""
    def one(name, u, T_amb, change):
        return {"case": name, "u": u, "T_amb": T_amb} | change

    none = {"key": None, "value": None}
    cases = [one(name, u, T_amb, change)
             for u in study["u"] for T_amb in study["T_amb_C"]
             for name, change in [("default", none), *study["no_feedback"].items()]]
    u_main = study["figure"]["u"]
    cases += [one(name, u_main, T_amb, change) for T_amb in study["variant_T_amb_C"]
              for name, change in sensitivity["variants"].items()]
    return cases


def case_config(case: dict, cfg: dict) -> dict:
    """``cfg`` with the case's leakage value (E9: β [1/K] or f_leak [-]); ``cfg`` unchanged."""
    if case["key"] is None:
        return cfg
    return apply_parameters([case["value"]], {}, {"parameters": [{"key": case["key"]}]}, cfg)[1]


def case_inputs(u: float, T_amb: float, T_fws_set: np.ndarray, cfg: dict) -> pd.DataFrame:
    """``solve_rack`` inputs of one curve: the golden rack with policy B's flows.

    Args:
        u: GPU utilisation [-].
        T_amb: outdoor dry bulb [°C].
        T_fws_set: set points [°C].
        cfg: full config.

    Returns:
        DataFrame, one row per set point, columns ``REQUIRED_INPUTS`` [units as ``solve_rack``].
    """
    policy = load_config(ANNUAL_CONFIG)["policies"]
    base = {k: v for k, v in cfg["golden_rack_inputs"].items() if not k.startswith("_")}
    base |= {"u": u, "T_amb": T_amb, "s_tcs": policy["s_tcs"],
             "V_fws_frac": policy["V_fws_frac"]}
    table = pd.DataFrame([base | {"T_fws_set": T} for T in T_fws_set])
    return table[list(REQUIRED_INPUTS)].astype(float)


def solve_cases(cases: list[dict], T_fws_set: np.ndarray, cfg: dict, workers: int
                ) -> pd.DataFrame:
    """Every curve solved, ``workers`` curves at a time.

    Args:
        cases: ``study_cases`` output [-].
        T_fws_set: set points of every curve [°C].
        cfg: full config; not mutated.
        workers: processes [-].

    Returns:
        ``solve_rack_batch`` columns plus ``case``, ``beta_perK`` [1/K] and ``f_leak`` [-].

    Raises:
        RuntimeError: a solve has ``status`` other than ``ok``.
    """
    tables = [case_inputs(c["u"], c["T_amb"], T_fws_set, cfg) for c in cases]
    configs = [case_config(c, cfg) for c in cases]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        solved = list(pool.map(solve_rack_batch, tables, configs))
    out = pd.concat([part.assign(case=c["case"], beta_perK=k["leakage"]["beta_perK"],
                                 f_leak=k["leakage"]["f_leak"])
                     for c, k, part in zip(cases, configs, solved, strict=True)],
                    ignore_index=True)
    failed = out["status"][out["status"] != "ok"]
    if len(failed):
        raise RuntimeError(f"leakage optimum: {len(failed)} failed solves "
                           f"{failed.value_counts().to_dict()}")
    return out


# --- what one curve says ----------------------------------------------------------------------

def _local_minima(values: np.ndarray) -> int:
    """Count of local minima, a bound counting if it is below its one neighbour."""
    v = values[np.r_[True, np.diff(values) != 0]]
    padded = np.r_[np.inf, v, np.inf]
    return int(((v < padded[:-2]) & (v < padded[2:])).sum())


def _first_from(T: np.ndarray, holds: np.ndarray) -> float:
    """Lowest T from which ``holds`` stays true up to the last point; NaN if it never does."""
    broken = np.flatnonzero(~holds)
    start = 0 if broken.size == 0 else broken[-1] + 1
    return float(T[start]) if start < len(T) else float("nan")


def _best_allowed(curve: pd.DataFrame, T_opt: float) -> dict:
    """Lowest total power among the points that meet every limit of ``ALLOWED_FLAGS``."""
    allowed = curve[(curve[list(ALLOWED_FLAGS)] == 0).all(axis=1)]
    if allowed.empty:
        return {"allowed_T_fws_set": np.nan, "allowed_T_j_max": np.nan,
                "allowed_P_total_W": np.nan, "allowed_is_optimum": False}
    best = allowed.loc[allowed["P_total_W"].idxmin()]
    return {"allowed_T_fws_set": float(best["T_fws_set"]),
            "allowed_T_j_max": float(best["T_j_max"]),
            "allowed_P_total_W": float(best["P_total_W"]),
            "allowed_is_optimum": bool(best["T_fws_set"] == T_opt)}


def _slopes(curve: pd.DataFrame, i: int) -> dict:
    """d/dT_fws_set of the total and its parts at point ``i`` [W/K], central (one-sided at a
    bound)."""
    T = curve["T_fws_set"].to_numpy()
    groups = {"P_total": ["P_total_W"], "P_IT": ["P_IT_W"],
              "W_pump": ["W_pump_tcs_W", "W_pump_fws_W"], "W_fan": ["W_fan_W"],
              "W_chiller": ["W_chiller_W"]}
    return {f"slope_{name}_WK": float(np.gradient(curve[cols].sum(axis=1).to_numpy(), T)[i])
            for name, cols in groups.items()}


def curve_summary(curve: pd.DataFrame, band_rel: float) -> dict:
    """Optimum and best allowed setting of one curve (decisions.md D42, rules 3-5).

    Args:
        curve: one case, sorted by ``T_fws_set`` [°C]: ``P_total_W`` and ``PARTS`` [W],
            ``T_j_max`` [°C], ``mode`` and the ``ALLOWED_FLAGS`` [1 violated / 0].
        band_rel: width of the flat band above the lowest total power [-].

    Returns:
        ``opt_*`` (lowest total power, C1 or not), ``slope_*_WK`` there [W/K], ``falling_part``
        (cooling part with the most negative slope), ``band_*_C`` (lowest and highest set point
        within ``band_rel``; the curve may leave the band in between), ``allowed_*`` (lowest total
        power meeting every limit), ``chiller_off_C`` and ``C1_from_C`` [°C].
    """
    T, P = curve["T_fws_set"].to_numpy(), curve["P_total_W"].to_numpy()
    i = int(P.argmin())
    bound = "low" if i == 0 else "high" if i == len(T) - 1 else ""
    slopes = _slopes(curve, i)
    cooling = {part: slopes[f"slope_W_{part}_WK"] for part in ("pump", "fan", "chiller")}
    falling = min(cooling, key=cooling.get)
    band = T[P <= P[i] * (1 + band_rel)]
    row = curve.iloc[i]
    return ({"n_points": len(T), "n_local_minima": _local_minima(P),
             "opt_T_fws_set": float(T[i]), "opt_interior": bound == "", "opt_at_bound": bound,
             "opt_mode": row["mode"], "opt_T_j_max": float(row["T_j_max"]),
             "opt_P_total_W": float(P[i])}
            | {f"opt_{c}": float(row[c]) for c in PARTS}
            | {"band_lo_C": float(band.min()), "band_hi_C": float(band.max())} | slopes
            | {"falling_part": falling if cooling[falling] < 0 else "none"}
            | _best_allowed(curve, T[i])
            | {"chiller_off_C": _first_from(T, curve["W_chiller_W"].to_numpy() == 0),
               "C1_from_C": _first_from(T, curve["C1"].to_numpy() == 1)})


def summarise(solved: pd.DataFrame, band_rel: float) -> pd.DataFrame:
    """One ``curve_summary`` row per case of ``solve_cases`` output."""
    rows = []
    for key, curve in solved.groupby(KEYS, sort=False):
        first = curve.iloc[0]
        rows.append(dict(zip(KEYS, key, strict=True))
                    | {"beta_perK": first["beta_perK"], "f_leak": first["f_leak"]}
                    | curve_summary(curve.reset_index(drop=True), band_rel))
    return pd.DataFrame(rows)


# --- figure -----------------------------------------------------------------------------------

def _line(ax: plt.Axes, T: np.ndarray, y: np.ndarray, over_from: float, color: str,
          width: float, gid: str) -> None:
    """A curve, dashed from ``over_from`` [°C] (T_j_max above the limit) up."""
    split = len(T) if np.isnan(over_from) else int(np.searchsorted(T, over_from))
    ax.plot(T[:split], y[:split], color=color, lw=width, solid_capstyle="round")
    if split < len(T):
        start = max(split - 1, 0)  # joins the solid part
        ax.plot(T[start:], y[start:], color=color, lw=width, ls="--", gid=gid)


def _totals_panel(ax: plt.Axes, curves: pd.DataFrame, summary: pd.DataFrame, temps: list[int],
                  T_j_lim: float) -> None:
    ring = {"ms": 8, "ls": "none", "zorder": 4, "mew": 2}
    for T_amb, color in zip(temps, RAMP, strict=True):
        curve, row = curves[curves["T_amb"] == T_amb], summary.loc[T_amb]
        _line(ax, curve["T_fws_set"].to_numpy(), curve["P_total_W"].to_numpy() / W_PER_KW,
              row["C1_from_C"], color, 2, f"over_{T_amb}")
        optimum = bool(row["opt_interior"]) and bool(row["allowed_is_optimum"])
        if not optimum and row["allowed_is_optimum"]:  # a sweep bound is neither mark
            raise ValueError(f"leakage figure: no optimum and no chip limit at {T_amb} °C air")
        x = row["opt_T_fws_set"] if optimum else row["allowed_T_fws_set"]
        y = (row["opt_P_total_W"] if optimum else row["allowed_P_total_W"]) / W_PER_KW
        ax.plot([x], [y], marker="o" if optimum else "D", mec=color,
                mfc=color if optimum else "white",
                gid=f"{'optimum' if optimum else 'limit'}_{T_amb}", **ring)
        if optimum:
            dx, dy, align = OPTIMUM_LABELS.get(T_amb, (0, -9, "center"))
            ax.annotate(f"{T_amb} °C air: {x:g} °C", (x, y), (dx, dy), textcoords="offset points",
                        ha=align, va="bottom" if dy > 0 else "top", fontsize=8.5, color=INK)
        else:
            ax.text(x + LIMIT_LABEL_DX_K, LIMIT_LABEL_KW,
                    f"{T_amb} °C air, limit: {T_j_lim:g} °C chip\n(not an optimum)",
                    ha="right", va="center", fontsize=8.5, color=INK)
    ax.set(xlim=(curves["T_fws_set"].min(), curves["T_fws_set"].max()), ylim=(107.5, 122),
           xlabel="Facility water set point T_fws_set (°C)",
           ylabel="Total power, IT + cooling (kW)")


def _parts_panel(ax: plt.Axes, curve: pd.DataFrame, row: pd.Series, T_from: float) -> None:
    shown = curve[curve["T_fws_set"] >= T_from]
    T = shown["T_fws_set"].to_numpy()
    change = {"leakage (IT)": shown["P_IT_W"] - row["opt_P_IT_W"],
              "fans": shown["W_fan_W"] - row["opt_W_fan_W"],
              "chiller": shown["W_chiller_W"] - row["opt_W_chiller_W"],
              "pumps": (shown["W_pump_tcs_W"] + shown["W_pump_fws_W"]
                        - row["opt_W_pump_tcs_W"] - row["opt_W_pump_fws_W"]),
              "total": shown["P_total_W"] - row["opt_P_total_W"]}
    for name, values in change.items():
        _line(ax, T, values.to_numpy() / W_PER_KW, row["C1_from_C"], PART_COLORS[name],
              2.6 if name == "total" else 2, f"over_part_{name}")
    ax.axhline(0, color=GRID, lw=1, zorder=0)
    ax.axvline(row["opt_T_fws_set"], color=MUTED, lw=1, ls=":", zorder=1)
    ax.axvline(row["chiller_off_C"], color=MUTED, lw=1, zorder=1, gid="chiller_off")
    y_top = ax.get_ylim()[1]
    note = {"fontsize": 8.5, "color": MUTED, "va": "top"}
    ax.text(row["chiller_off_C"] + 0.3, y_top, f"chiller off\n{row['chiller_off_C']:g} °C", **note)
    ax.text(row["opt_T_fws_set"] + 0.3, y_top, f"lowest total\n{row['opt_T_fws_set']:g} °C",
            **note)
    # relief rule: names beside the lines where they are well apart, ink not series colour
    places = {"leakage (IT)": (36.0, (-6, 6), "right"), "fans": (38.0, (0, -12), "center"),
              "total": (42.0, (6, -8), "left"),
              "pumps": (35.0, (0, -9), "center")}
    for name, (x, offset, align) in places.items():
        y = float(np.interp(x, T, change[name])) / W_PER_KW
        ax.annotate(name, (x, y), offset, textcoords="offset points", fontsize=8.5, color=INK,
                    ha=align, va="center")
    ax.text(T_from + 0.2, CHILLER_LABEL_KW, "chiller", fontsize=8.5, color=INK, va="center")
    ax.set(xlim=(T_from, T.max()), xlabel="Facility water set point T_fws_set (°C)",
           ylabel="Change from the lowest total (kW)")


def _style(ax: plt.Axes, title: str) -> None:
    ax.set_title(title, fontsize=10, color=INK, loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, labelsize=9, labelcolor=MUTED)
    ax.xaxis.label.set(fontsize=9, color=MUTED)
    ax.yaxis.label.set(fontsize=9, color=MUTED)


def figure(curves: pd.DataFrame, summary: pd.DataFrame) -> Figure:
    """Left: total power against T_fws_set; right: what changes around one optimum.

    Args:
        curves: ``leakage_optimum_curves_v1.csv`` (``T_fws_set`` [°C], powers [W]).
        summary: ``leakage_optimum_v1.csv``.
    """
    spec, cfg = load_config(STUDY_CONFIG)["figure"], load_config()
    T_j_lim = cfg["T_j_lim_C"]
    curves = curves[curves["u"] == spec["u"]]
    s = summary[(summary["case"] == "default") & (summary["u"] == spec["u"])].set_index("T_amb")
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 5.6), dpi=160)
    fig.subplots_adjust(left=0.065, right=0.985, bottom=0.2, top=0.8, wspace=0.22)
    _totals_panel(left, curves, s, spec["T_amb_C"], T_j_lim)
    parts_T = spec["parts_T_amb_C"]
    _parts_panel(right, curves[curves["T_amb"] == parts_T], s.loc[parts_T], spec["parts_from_C"])
    _style(left, "Total power at four outdoor temperatures")
    _style(right, f"What changes around the optimum, {parts_T} °C outside")
    fig.text(0.008, 0.965, "In mild weather the best water temperature balances fan power "
             "against chip leakage", fontsize=13, fontweight="bold", color=INK, va="top")
    fig.text(0.008, 0.905, f"One rack at {spec['u']:.0%} load, fixed pump speed and facility "
             "flow; steady-state model estimates", fontsize=9.5, color=MUTED, va="top")
    fig.text(0.008, 0.015, f"Dashed: hottest chip above {T_j_lim:g} °C. Left axis cut at "
             "122 kW. W-class limits are not applied: water above 40 °C needs class W45.\n"
             "Fan power and leakage parameters are assumed, not measured (decisions.md D42).",
             fontsize=8.5, color=MUTED, va="bottom", linespacing=1.5)
    return fig


def draw() -> None:
    fig = figure(pd.read_csv(CURVES_CSV), pd.read_csv(SUMMARY_CSV))
    fig.savefig(FIG_PATH, facecolor="white")
    plt.close(fig)
    print(f"wrote {FIG_PATH}")


# --- run --------------------------------------------------------------------------------------

def check_matlab(solved: pd.DataFrame, study: dict, workers: int) -> bool:
    """Solve the four plotted curves again in MATLAB and compare (V6 rules; D25)."""
    spec = study["figure"]
    sample = solved[(solved["case"] == "default") & (solved["u"] == spec["u"])
                    & solved["T_amb"].isin(spec["T_amb_C"])].reset_index(drop=True)
    tolerance = load_config(ANNUAL_CONFIG)["spot_check"]["scaled_error_max"]
    _, failures, worst, passed = matlab_compare(sample, workers, tolerance)
    print(f"MATLAB: {len(sample)} rows, worst scaled error {worst:.3g}, passed {passed}")
    if not passed:
        print(failures.head(20).to_string())
    return passed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--figure", action="store_true", help="redraw from the CSVs")
    parser.add_argument("--matlab", action="store_true", help="also compare in MATLAB")
    args = parser.parse_args(argv)
    if args.figure:
        draw()
        return 0
    study, cfg = load_config(STUDY_CONFIG), load_config()
    box = load_config(BOUNDS_CONFIG)["T_fws_set"]
    n = round((box["max"] - box["min"]) / study["T_fws_set_step_K"]) + 1
    T_fws_set = np.linspace(box["min"], box["max"], n)
    cases = study_cases(study, json.loads(SENSITIVITY_CONFIG.read_text(encoding="utf-8")))
    start = time.perf_counter()
    solved = solve_cases(cases, T_fws_set, cfg, args.workers)
    print(f"{len(cases)} curves, {len(solved)} solves in {time.perf_counter() - start:.0f} s")
    summarise(solved, study["flat_band_rel"]).to_csv(SUMMARY_CSV, index=False)
    solved[solved["case"] == "default"][CURVE_COLUMNS].to_csv(CURVES_CSV, index=False)
    print(f"wrote {SUMMARY_CSV}\nwrote {CURVES_CSV}")
    draw()
    if args.matlab and not check_matlab(solved, study, args.workers):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
