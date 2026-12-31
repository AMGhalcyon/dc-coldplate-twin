"""The "Annual results" page: the stored year of policies A, B and C (decisions.md D41, D44)."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dcct.annual.comparison import comparison_rows
from dcct.physics.config import REPO_ROOT

ANNUAL_CSV = REPO_ROOT / "reports" / "policy_c_v2.csv"
SPLIT_CSV = REPO_ROOT / "reports" / "best_fixed_v1.csv"
COPPER, ICE, SAGE, IVORY = "#d08a55", "#a9d3dc", "#7f9c8e", "#efe8da"


def _layout(fig: go.Figure, height: int, x_title: str) -> go.Figure:
    fig.update_layout(height=height, xaxis_title=x_title, margin={"t": 10, "b": 10, "l": 10},
                      yaxis={"autorange": "reversed"},
                      legend={"orientation": "h", "yref": "container", "y": 0,
                              "yanchor": "bottom"})
    return fig


def comparison_figure(rows: pd.DataFrame) -> go.Figure:
    """``comparison_rows``: change in annual energy against policy B at W32 [%]."""
    names = [f"{r.site.title()}, {r.workload}" for r in rows.itertuples()]
    fig = go.Figure()
    for row, name in zip(rows.itertuples(), names, strict=True):
        fig.add_scatter(x=[row.C, row.A], y=[name, name], mode="lines", showlegend=False,
                        line={"color": "#3a5146", "width": 2}, hoverinfo="skip")
    hollow = ["circle-open" if hours else "circle" for hours in rows["A_hours"]]
    for column, label, symbol, color in (
            ("C", "C: optimized every hour", "diamond", COPPER),
            ("F", "Best fixed setting", "triangle-up", ICE),
            ("A", "A: fixed 18 °C water (hollow: hours over a limit)", hollow, SAGE)):
        fig.add_scatter(x=rows[column], y=names, mode="markers", name=label,
                        marker={"symbol": symbol, "color": color, "size": 12,
                                "line": {"width": 2}},
                        hovertemplate="%{x:+.1f} %<extra></extra>")
    fig.add_vline(x=0, line_color=IVORY, annotation_text="B: fixed 30 °C water")
    return _layout(fig, 430, "Change in IT + cooling energy (%)")


def split_figure(split: pd.DataFrame) -> go.Figure:
    """Policy C's saving over B of the same class [%]: better fixed setting + hourly control."""
    names = [f"{r.site.title()}, {r.workload} {r.w_class}"
             + (" †" if r.B_hours_over_a_limit else "") for r in split.itertuples()]
    fig = go.Figure([
        go.Bar(y=names, x=split[column], orientation="h", name=label, marker_color=color,
               hovertemplate="%{x:.2f} %<extra></extra>")
        for column, label, color in (("from_fixed_pct", "Better fixed setting", ICE),
                                     ("from_hourly_pct", "Hourly control", COPPER))])
    fig.update_layout(barmode="relative")
    return _layout(fig, 520, "Saving against policy B (%)")


def show() -> None:
    st.title("A year of three policies")
    st.write("One year of 2025 weather (ERA5) at three climates and two AI workloads, solved hour "
             "by hour. Policy A holds the facility water at 18 °C, policy B at the water class "
             "limit minus 2 K, and policy C chooses three settings every hour.")
    table, split = pd.read_csv(ANNUAL_CSV), pd.read_csv(SPLIT_CSV)
    config = {"displayModeBar": False}
    st.subheader("Energy against fixed warm water, water class W32")
    st.plotly_chart(comparison_figure(comparison_rows(split, table)), config=config)
    st.caption("The best fixed setting is tuned with full-year hindsight.")
    st.subheader("Where policy C's saving comes from")
    st.plotly_chart(split_figure(split), config=config)
    worst = split["B_hours_over_a_limit"].max()
    st.caption(f"† Policy B at W40 breaks the chip limit in {worst:,} hours, so it is not a "
               "like-for-like comparison.")
    st.subheader("All runs")
    table = table[~table["repeat"]]
    table = table.assign(site=table["site"].str.title())
    columns = {"site": "Site", "workload": "Workload", "policy": "Policy", "w_class": "Class",
               "E_total_MWh": "Total energy (MWh)", "E_cool_MWh": "Cooling energy (MWh)",
               "T_j_max_C": "Hottest chip (°C)", "hours_any_uncontrolled": "Hours over a limit"}
    st.dataframe(table[list(columns)].rename(columns=columns).round(1), hide_index=True)
    st.caption("Policy C's settings were chosen and checked at the default leakage parameters "
               "only; one of its hours was repaired after the run. Model estimates for an "
               "illustrative 120 kW rack, not measurements. Details: the repository's README and "
               "docs/decisions.md D41.")
