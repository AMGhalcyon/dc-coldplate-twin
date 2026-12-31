"""The interactive app (SPEC §13; decisions.md D43).

    streamlit run app/streamlit_app.py      # from the repository root

The numbers shown come from the physics solver; the surrogate draws the power curve and searches
for the optimized setting. No equation is computed here.
"""

import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))  # the host installs no package

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402

from dcct.annual.weather import ANNUAL_CONFIG  # noqa: E402
from dcct.optimize.operational import (  # noqa: E402
    DECISION,
    Condition,
    condition,
    evaluate,
    load_optimize_config,
)
from dcct.optimize.verify import (  # noqa: E402
    SOLVE_ERRORS,
    VERIFIED,
    solver_check,
    verified_optimum,
)
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.constraints import dew_point  # noqa: E402
from dcct.physics.solve_rack import solve_rack  # noqa: E402
from dcct.sensitivity.sobol import apply_parameters  # noqa: E402
from dcct.surrogate.models import load_model  # noqa: E402
from dcct.viz.twin import live_svg  # noqa: E402

MODEL = REPO_ROOT / "models" / "surrogate_final_v1.joblib"
FIGURES = REPO_ROOT / "reports" / "figures"
ANNUAL_CSV = REPO_ROOT / "reports" / "policy_c_v2.csv"
CURVE_POINTS = 121  # T_fws_set every 0.25 K across the sampling box
SHOWN_MOVE_K = 0.05  # an input that moves the chip temperature less than this gets no bar
CACHE_ENTRIES = 64
# the D27 inputs of config/sensitivity.json, in words
NAMES = {"R_jc_KW": "Chip-to-lid resistance", "R_tim_Kcm2W": "Thermal paste resistance",
         "f_leak": "Leakage share of chip power", "beta_perK": "Leakage rise per degree",
         "eta_II": "Chiller efficiency", "cdu_approach_K": "Heat exchanger approach",
         "eta_max": "Pump efficiency", "dry_cooler_fan_power_frac": "Outdoor fan power"}
FAILURES = {"runaway": "thermal runaway, so there is no steady state",
            "out_of_property_range": "a coolant temperature leaves the property table",
            "not_converged": "the solver did not converge"}
UNITS = {"C1": " K", "C2": " K", "C3": " K", "C4": " K", "C5": " m/s", "C6": " (Reynolds)"}
ONLY_DEFAULTS = ("**Optimized, and inside every limit, at the default model parameters only. With "
                 "other parameter values this setting may break a limit.**")
BLUE, AMBER, GREEN, GREY, RED = "#2370cd", "#f47230", "#00b894", "#8a8a8a", "#c0392b"


# --- data and solves --------------------------------------------------------------------------

@st.cache_resource
def configs() -> dict:
    """The config files: rack, slider bounds, policies, D27 ranges and optimizer settings."""
    return {"cfg": load_config(),
            "bounds": load_config(REPO_ROOT / "config" / "sampling_bounds.json"),
            "annual": load_config(ANNUAL_CONFIG),
            "sens": load_config(REPO_ROOT / "config" / "sensitivity.json"),
            "settings": load_optimize_config()}


@st.cache_resource
def surrogate():
    """The committed surrogate (D39); ``load_model`` checks its hash and library versions."""
    return load_model(MODEL)


def condition_of(values: dict, w_class: str) -> Condition:
    """The optimizer's ``Condition`` for the sidebar values [units as ``solve_rack``].

    The topology goes on the condition and not in the config, which would resize the pump.
    """
    cfg = configs()["cfg"]
    T_dew_C = dew_point(cfg["room"]["T_room_C"], values["RH_room"], cfg)
    cond = condition(values["u"], values["T_amb"], T_dew_C, w_class, cfg)
    return replace(cond, R_tim_Kcm2W=values["R_tim_Kcm2W"], phi_UA=values["phi_UA"],
                   gpus_in_series=values["gpus_in_series"])


@st.cache_data(max_entries=CACHE_ENTRIES)
def solved_point(values: tuple, w_class: str) -> tuple[dict | None, dict]:
    """``solver_check`` at the sidebar values: (outputs or None, {broken flag: excess})."""
    v = dict(values)
    x = np.array([v[name] for name in DECISION])
    return solver_check(x, condition_of(v, w_class), configs()["cfg"])


@st.cache_data(max_entries=CACHE_ENTRIES)
def input_ranges(values: tuple) -> list[dict]:
    """T_j_max [°C] with each D27 input alone at either end of its range; None if it fails."""
    rows = []
    for spec in configs()["sens"]["parameters"]:
        ends = []
        for value in (spec["min"], spec["max"]):
            inputs, cfg = apply_parameters([value], dict(values), {"parameters": [spec]},
                                           configs()["cfg"])
            try:
                ends.append((value, solve_rack(inputs, cfg)["T_j_max"]))
            except SOLVE_ERRORS:
                ends.append((value, None))
        rows.append({"name": NAMES[spec["name"]], "ends": ends})
    return rows


@st.cache_data(max_entries=CACHE_ENTRIES)
def power_curve(values: tuple, w_class: str) -> pd.DataFrame:
    """Surrogate P_total [W] against T_fws_set [°C] at the sidebar's flows, and whether C1 to
    C6 are met (``ok``; C7 holds inside the sliders)."""
    v, c = dict(values), configs()
    bounds = c["bounds"]["T_fws_set"]
    T_C = np.linspace(bounds["min"], bounds["max"], CURVE_POINTS)
    x = np.column_stack([T_C, np.full(len(T_C), v["s_tcs"]), np.full(len(T_C), v["V_fws_frac"])])
    P_W, g = evaluate(surrogate(), x, condition_of(v, w_class), 0.0, c["cfg"], c["settings"])
    return pd.DataFrame({"T_fws_set": T_C, "P_total_W": np.where(np.isfinite(P_W), P_W, np.nan),
                         "ok": (g <= 0).all(axis=1)  # C3 is not among the surrogate's margins
                         & (T_C <= c["cfg"]["constraints"]["w_class_limits_C"][w_class])})


def limit_rows(out: dict, violations: dict, values: dict, w_class: str) -> pd.DataFrame:
    """C1–C7 at the solved point: value, what is allowed and whether it is met (SPEC §5.8)."""
    cfg = configs()["cfg"]
    c = cfg["constraints"]
    T_dew_C = dew_point(cfg["room"]["T_room_C"], values["RH_room"], cfg)
    rows = [
        ("C1", "C1 chip temperature", f"{out['T_j_max']:.1f} °C",
         f"at most {cfg['T_j_lim_C'] - c['T_j_margin_K']:g} °C"),
        ("C2", "C2 supply above dew point", f"{out['T_tcs_sup']:.1f} °C",
         f"at least {T_dew_C + c['dew_margin_K']:.1f} °C"),
        ("C3", "C3 water within W-class", f"{values['T_fws_set']:.2f} °C",
         f"at most {c['w_class_limits_C'][w_class]} °C ({w_class})"),
        ("C4", "C4 coolant return", f"{out['T_tcs_ret']:.1f} °C",
         f"at most {c['T_tcs_ret_max_C']:g} °C"),
        ("C5", "C5 manifold velocity", f"{out['v_manifold_ret_ms']:.2f} m/s",
         f"at most {c['v_manifold_max_ms']:g} m/s"),
        ("C6", "C6 laminar flow", f"Re {out['Re_max']:.0f}",
         f"at most {cfg['plate']['Re_laminar_max']:g}"),
        ("C7", "C7 pump and fan speeds",
         f"chip pump {out['s_tcs']:.0%}, fans {out['s_fan']:.0%}", "within range"),
    ]

    def status(flag: str) -> str:
        if flag not in violations:
            return "met"
        excess = violations[flag]
        return "broken" if excess is None else f"broken by {excess:.3g}{UNITS[flag]}"

    return pd.DataFrame([{"Limit": label, "Value": value, "Allowed": allowed,
                          "Status": status(flag)} for flag, label, value, allowed in rows])


# --- figures ----------------------------------------------------------------------------------

def power_figure(cases: dict[str, dict]) -> go.Figure:
    """Cooling power by part [kW], one bar per case of ``solve_rack`` outputs."""
    parts = (("pumps", ("W_pump_tcs_W", "W_pump_fws_W"), GREY), ("fans", ("W_fan_W",), BLUE),
             ("chiller", ("W_chiller_W",), GREEN))
    fig = go.Figure([go.Bar(name=name, x=list(cases), marker_color=color,
                            y=[sum(out[k] for k in keys) / 1e3 for out in cases.values()])
                     for name, keys, color in parts])
    fig.update_layout(barmode="stack", yaxis_title="Cooling power (kW)", height=360,
                      margin={"t": 10, "b": 10})
    return fig


def chip_figure(T_j_C: float, ranges: list[dict], limit_C: float) -> go.Figure:
    """One bar per input that moves T_j_max: from its lowest to its highest solved value [°C]."""
    bars = []
    for row in ranges:
        T_solved = [T for _, T in row["ends"] if T is not None]
        failed = len(T_solved) < len(row["ends"])
        if failed or max(abs(T - T_j_C) for T in T_solved) > SHOWN_MOVE_K:
            name = row["name"] + (" (no steady state at one end)" if failed else "")
            bars.append((name, min([T_j_C, *T_solved]), max([T_j_C, *T_solved])))
    bars.sort(key=lambda bar: bar[2] - bar[1])
    names = [name for name, _, _ in bars]
    fig = go.Figure([
        go.Bar(y=names, x=[hi - lo for _, lo, hi in bars], base=[lo for _, lo, _ in bars],
               orientation="h", marker_color=BLUE, name="range of that input",
               customdata=[[lo, hi] for _, lo, hi in bars],
               hovertemplate="%{customdata[0]:.1f} to %{customdata[1]:.1f} °C<extra></extra>"),
        go.Scatter(y=names, x=[T_j_C] * len(names), mode="markers", name="solved value",
                   marker={"symbol": "line-ns", "size": 22, "line": {"width": 4, "color": AMBER}})])
    fig.add_vline(x=limit_C, line_dash="dash", line_color=RED,
                  annotation_text=f"{limit_C:g} °C limit", annotation_position="top")
    fig.update_layout(xaxis_title="Hottest chip (°C)", height=130 + 40 * len(names),
                      margin={"t": 30, "b": 10})
    return fig


def curve_figure(curve: pd.DataFrame, T_now_C: float, P_now_W: float, class_limit_C: float,
                 w_class: str) -> go.Figure:
    """Total power [kW] against T_fws_set [°C], dashed where a limit is broken."""
    P_kW = curve["P_total_W"] / 1e3
    bad = ~curve["ok"]
    # one point into the good part on each side, so the two lines join
    dashed = bad | bad.shift(1, fill_value=False) | bad.shift(-1, fill_value=False)
    T = curve["T_fws_set"]
    fig = go.Figure([
        go.Scatter(x=T, y=P_kW.where(curve["ok"]), mode="lines", name="within limits",
                   line={"color": BLUE, "width": 3}),
        go.Scatter(x=T, y=P_kW.where(dashed), mode="lines", name="breaks a limit",
                   line={"color": AMBER, "width": 2, "dash": "dash"}),
        go.Scatter(x=[T_now_C], y=[P_now_W / 1e3], mode="markers", name="your setting",
                   marker={"size": 12, "color": RED})])
    if P_kW.notna().any():
        i = P_kW.idxmin()
        note = "" if curve["ok"][i] else " (breaks a limit)"
        fig.add_scatter(x=[T[i]], y=[P_kW[i]], mode="markers", name=f"lowest on this curve{note}",
                        marker={"size": 15, "symbol": "diamond-open", "color": GREEN,
                                "line": {"width": 3}})
    fig.add_vline(x=class_limit_C, line_dash="dot", line_color=GREY,
                  annotation_text=f"{w_class} limit")
    fig.update_layout(xaxis_title="Facility water set point (°C)",
                      yaxis_title="Total power, IT + cooling (kW)", height=430,
                      margin={"t": 30, "b": 10})
    return fig


def plot(fig: go.Figure) -> None:
    """Show ``fig`` with its legend under it, so that it stays readable on a phone."""
    fig.update_layout(legend={"orientation": "h", "yref": "container", "y": 0,
                              "yanchor": "bottom"})
    st.plotly_chart(fig, config={"displayModeBar": False})


# --- page -------------------------------------------------------------------------------------

def sidebar() -> tuple[dict, str, bool]:
    """(``solve_rack`` inputs, W-class, whether Optimize was pressed)."""
    c = configs()
    cfg, bounds, policy = c["cfg"], c["bounds"], c["annual"]["policies"]
    limits, w_default = cfg["constraints"]["w_class_limits_C"], cfg["constraints"]["w_class"]

    def slider(key: str, label: str, value: float, step: float) -> float:
        return st.sidebar.slider(label, float(bounds[key]["min"]), float(bounds[key]["max"]),
                                 float(value), step, key=key)

    st.sidebar.header("Conditions")
    values = {"u": slider("u", "GPU load", 0.9, 0.01),
              "T_amb": slider("T_amb", "Outdoor air (°C)", 20.0, 0.5),
              "RH_room": slider("RH_room", "Room relative humidity", 0.5, 0.01)}
    w_class = st.sidebar.selectbox("Facility water class", list(limits),
                                   index=list(limits).index(w_default), key="w_class")
    series = st.sidebar.radio("GPUs in series on one coolant branch",
                              bounds["gpus_in_series"]["values"], horizontal=True,
                              key="gpus_in_series")
    st.sidebar.header("Settings")
    values |= {
        "T_fws_set": slider("T_fws_set", "Facility water set point (°C)",
                            limits[w_default] + policy["B_offset_K"], 0.25),
        "s_tcs": slider("s_tcs", "Chip pump speed", policy["s_tcs"], 0.01),
        "V_fws_frac": slider("V_fws_frac", "Facility water flow (× design)",
                             policy["V_fws_frac"], 0.01),
        "R_tim_Kcm2W": cfg["plate"]["R_tim_Kcm2W"], "phi_UA": cfg["cdu"]["phi_UA"],
        "gpus_in_series": series}
    pressed = st.sidebar.button("Optimize", key="optimize", type="primary",
                                help="Search for the three settings that use the least total "
                                     "power and meet every limit.")
    return values, w_class, pressed


def show_optimum(values: dict, w_class: str, pressed: bool) -> dict | None:
    """The Optimize result, kept until an input changes; returns its solved outputs, if any."""
    key = (tuple(sorted(values.items())), w_class)
    if pressed:
        with st.spinner("Searching, then checking with the physics model…"):
            c = configs()
            st.session_state["optimum"] = (key, verified_optimum(
                surrogate(), condition_of(values, w_class), c["cfg"], c["settings"]))
    stored = st.session_state.get("optimum")
    if stored is None or stored[0] != key:
        st.session_state.pop("optimum", None)
        return None
    result = stored[1]
    if result["status"] != VERIFIED:
        broken = ", ".join(f if e is None else f"{f} by {e:.3g}{UNITS.get(f, '')}"
                           for f, e in result["violations"].items())
        st.warning(f"No allowed setting found at these conditions. The closest the search got "
                   f"breaks {broken}.")
        return None
    best = values | {name: result[name] for name in DECISION}
    out, _ = solved_point(tuple(sorted(best.items())), w_class)
    st.success(f"Water {result['T_fws_set']:.2f} °C, chip pump {result['s_tcs']:.0%}, facility "
               f"flow {result['V_fws_frac']:.0%} of design.")
    st.markdown(ONLY_DEFAULTS)
    left, right = st.columns(2)
    left.metric("Optimized total power", f"{out['P_total_W'] / 1e3:.2f} kW")
    right.metric("Optimized hottest chip", f"{out['T_j_max']:.1f} °C")
    return out


def show_chip(out: dict, values: tuple) -> None:
    """The chip temperature with the D27 ranges, and what they say in words."""
    c = configs()
    cfg, settings = c["cfg"], c["settings"]
    limit_C = cfg["T_j_lim_C"] - cfg["constraints"]["T_j_margin_K"]
    st.subheader("Chip temperature at your settings, and what is not known about it")
    ranges = input_ranges(values)
    plot(chip_figure(out["T_j_max"], ranges, limit_C))
    highest = {r["name"]: max((T for _, T in r["ends"] if T is not None), default=-np.inf)
               for r in ranges}
    past = out["T_j_max"] > limit_C
    floor_C = out["T_j_max"] + SHOWN_MOVE_K if past else limit_C
    over = ", ".join(f"{name.lower()} (up to {T:.0f} °C)" for name, T in highest.items()
                     if T > floor_C)
    if past:
        higher = f" Moving one input to the end of its range can push it higher: {over}."
        st.warning(f"The chip is already past the {limit_C:g} °C limit at these settings."
                   + (higher if over else ""))
    elif over:
        st.warning(f"Moving one input to the end of its range can take the chip past the "
                   f"{limit_C:g} °C limit: {over}.")
    for row in ranges:
        for value, T in row["ends"]:
            if T is None:
                st.warning(f"{row['name']} at {value:g}: no steady state.")
    margin_K = settings["z0"] * settings["sigma"]["T_j_max"]
    st.caption(f"Inputs are moved one at a time. Several together can be worse. This is not a "
               f"confidence interval. The fast model used for the curve and for Optimize keeps a "
               f"margin of ±{margin_K:.3f} K on this temperature.")


def show_live(values: dict, w_class: str, pressed: bool) -> None:
    """Drawing, numbers, power parts, chip temperature, power curve and limits."""
    c = configs()
    cfg, key = c["cfg"], tuple(sorted(values.items()))
    optimum = show_optimum(values, w_class, pressed)
    out, violations = solved_point(key, w_class)
    if out is None:
        st.error(f"No solution at these settings: {FAILURES[next(iter(violations))]}.")
        return
    st.image(live_svg(out, values, cfg, c["bounds"]), width="stretch",
             alt=f"Cooling loop: hottest chip {out['T_j_max']:.0f} °C, cooling power "
                 f"{out['P_cool_W'] / 1e3:.1f} kW")
    for column, (label, text) in zip(st.columns(4), (
            ("Hottest chip", f"{out['T_j_max']:.1f} °C"),
            ("IT power", f"{out['P_IT_W'] / 1e3:.2f} kW"),
            ("Cooling power", f"{out['P_cool_W'] / 1e3:.2f} kW"),
            ("Total power", f"{out['P_total_W'] / 1e3:.2f} kW")), strict=True):
        column.metric(label, text)
    st.subheader("Where the cooling power goes")
    plot(power_figure({"Your settings": out} | ({"Optimized": optimum} if optimum else {})))
    show_chip(out, key)
    st.subheader("Total power against the water temperature")
    plot(curve_figure(power_curve(key, w_class), values["T_fws_set"], out["P_total_W"],
                      cfg["constraints"]["w_class_limits_C"][w_class], w_class))
    st.caption("At your load, weather and flows, at the default model parameters. Drawn by the "
               "fast model; the line is dashed where a limit from C1 to C6 is broken.")
    st.subheader("Limits at your settings")
    st.table(limit_rows(out, violations, values, w_class), hide_index=True)


def show_annual() -> None:
    """The stored year of policies A, B and C (D41)."""
    st.write("One year of 2025 weather (ERA5) at three climates and two AI workloads, solved hour "
             "by hour. Policy A holds the facility water at 18 °C, policy B at the water class "
             "limit minus 2 K, and policy C chooses three settings every hour.")
    st.image(str(FIGURES / "policy_comparison_w32.png"), width="stretch",
             alt="Change in annual energy of policies A and C against policy B at W32")
    st.image(str(FIGURES / "saving_split.png"), width="stretch",
             alt="Policy C's saving split into better fixed setting and hourly control")
    table = pd.read_csv(ANNUAL_CSV)
    table = table[~table["repeat"]]
    table = table.assign(site=table["site"].str.title())
    columns = {"site": "Site", "workload": "Workload", "policy": "Policy", "w_class": "Class",
               "E_total_MWh": "Total energy (MWh)", "E_cool_MWh": "Cooling energy (MWh)",
               "T_j_max_C": "Hottest chip (°C)", "hours_any_uncontrolled": "Hours over a limit"}
    st.dataframe(table[list(columns)].rename(columns=columns).round(1), hide_index=True)
    st.caption("Policy C's settings were chosen and checked at the default leakage parameters "
               "only. Details: the repository's README and docs/decisions.md D41.")


def main() -> None:
    st.set_page_config(page_title="Rack cooling digital twin", layout="wide")
    st.title("Liquid cooling of an AI rack")
    st.info("Model estimates for an illustrative 120 kW rack, not measurements.")
    values, w_class, pressed = sidebar()
    live, annual = st.tabs(["Live", "Annual results"])
    with live:
        show_live(values, w_class, pressed)
    with annual:
        show_annual()


if __name__ == "__main__":
    main()
