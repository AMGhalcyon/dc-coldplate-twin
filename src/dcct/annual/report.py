"""Monthly energy figure of the annual runs (SPEC §12, P7; decisions.md D29).

The figure stacks the cooling energy and the IT energy a policy adds above policy A's, not the
whole IT energy: IT is 72–82 MWh a month against 1–25 MWh of cooling, so a full stack would hide
the differences between policies. The height of a bar then equals the monthly total energy
(IT + cooling) minus policy A's IT energy, so the difference between two bars is the difference
in total energy. Everything is MWh; one hourly row is 1 h.
"""

import itertools
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from dcct.annual.findings import MWH_PER_WH
from dcct.annual.workload import PROFILES

COMPONENTS = ("pumps", "fans", "chiller", "added_leakage")  # stack order, bottom to top
LABELS = {"pumps": "Pumps (TCS + FWS)", "fans": "Dry-cooler fans", "chiller": "Chiller",
          "added_leakage": "IT energy added vs policy A (leakage)"}
# Categorical slots 1-4 of the reference palette, in order (dataviz skill; validated on white)
COLORS = {"pumps": "#257de0", "fans": "#f47230", "chiller": "#00b894", "added_leakage": "#f2a600"}
INK, INK_SECONDARY, GRID = "#191919", "#666666", "#e5e5e5"
MONTHS = range(1, 13)
CAPTION = ("Energy above policy A's IT; A's added leakage is 0 by definition. Bars per month, "
           "left to right: {order}. Model-estimated, under stated assumptions. Data: {data_file}.")


def monthly_energy(hourly: pd.DataFrame) -> pd.DataFrame:
    """Monthly cooling energy by component and the IT energy added above policy A [MWh].

    Args:
        hourly: complete ``solve_all`` output; the bias runs are left out [-].

    Returns:
        DataFrame, one row per site × workload × set point × month: ``pumps_MWh`` (TCS + FWS),
        ``fans_MWh``, ``chiller_MWh`` (together the cooling energy) and ``added_leakage_MWh`` =
        the run's IT energy minus policy A's of the same site, workload and month (0 for A).

    Raises:
        ValueError: ``hourly`` has a failed hour.
    """
    if (hourly["status"] != "ok").any():
        raise ValueError("monthly_energy: failed hours present; run check_complete first")
    b = hourly[~hourly["biased"]]
    keys = ["site", "workload", "setpoint", b["time_local"].dt.month.rename("month")]
    mwh = b.groupby(keys)[["P_IT_W", "W_pump_tcs_W", "W_pump_fws_W", "W_fan_W",
                           "W_chiller_W"]].sum() * MWH_PER_WH
    it = mwh["P_IT_W"].unstack("setpoint")
    added = it.sub(it["A"], axis=0).stack().reorder_levels(mwh.index.names)
    out = pd.DataFrame({"pumps_MWh": mwh["W_pump_tcs_W"] + mwh["W_pump_fws_W"],
                        "fans_MWh": mwh["W_fan_W"], "chiller_MWh": mwh["W_chiller_W"],
                        "added_leakage_MWh": added})
    return out.reset_index()


def write_monthly_csv(monthly: pd.DataFrame, path: Path) -> None:
    """Write ``monthly_energy`` as CSV, the figure's data (column ``setpoint`` is named ``policy``).

    Args:
        monthly: ``monthly_energy`` output [-].
        path: CSV file to write; its folder is created [-].
    """
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    monthly.rename(columns={"setpoint": "policy"}).to_csv(path, index=False)


def plot_monthly_energy(monthly: pd.DataFrame, cfg: dict, path: Path, data_file: str) -> Figure:
    """One panel per workload (rows) and site (columns), three bars per month, one shared y-axis.

    Args:
        monthly: ``monthly_energy`` output [-].
        cfg: ``config/annual.json`` (site labels, year) [-].
        path: PNG file to write; its folder is created [-].
        data_file: name of the CSV with the plotted data, quoted in the caption [-].

    Returns:
        The figure (also saved to ``path``).

    Raises:
        ValueError: a stack part is negative (stacked bars would be wrong).
    """
    parts = [f"{c}_MWh" for c in COMPONENTS]
    if (monthly[parts] < 0).any().any():
        raise ValueError("plot_monthly_energy: negative stack part")
    sites = [s for s in cfg["sites"] if s in set(monthly["site"])]
    workloads = [w for w in PROFILES if w in set(monthly["workload"])]
    setpoints = sorted(monthly["setpoint"].unique())
    top = 1.05 * monthly[parts].sum(axis=1).max()
    fig = Figure(figsize=(4.4 * len(sites), 3.2 * len(workloads) + 1.3))
    axes = fig.subplots(len(workloads), len(sites), sharey=True, squeeze=False)
    offsets, width = np.linspace(-0.27, 0.27, len(setpoints)), 0.24
    for (row, workload), (col, site) in itertools.product(enumerate(workloads), enumerate(sites)):
        ax = axes[row, col]
        for i, (offset, setpoint) in enumerate(zip(offsets, setpoints, strict=True)):
            g = (monthly[(monthly["site"] == site) & (monthly["workload"] == workload)
                         & (monthly["setpoint"] == setpoint)].set_index("month")[parts]
                 .reindex(MONTHS, fill_value=0.0))
            bottom = np.zeros(len(MONTHS))
            for part in COMPONENTS:
                ax.bar(np.array(MONTHS) + offset, g[f"{part}_MWh"], width, bottom=bottom,
                       color=COLORS[part], edgecolor="white", linewidth=0.7,
                       label=LABELS[part] if row == col == i == 0 else None)
                bottom += g[f"{part}_MWh"].to_numpy()
        ax.set_title(f"{cfg['sites'][site]['label']}, {workload}", color=INK, fontsize=10)
        # bar order under the first month, so it is read off the panel and not only the caption
        ax.text(0.6, -0.1, " · ".join(s.removeprefix("B_") for s in setpoints), ha="left",
                va="top", fontsize=7, color=INK_SECONDARY, transform=ax.get_xaxis_transform())
        ax.set_xticks(list(MONTHS), list("JFMAMJJASOND"))
        ax.set_ylim(0, top)
        ax.grid(axis="y", color=GRID)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        if row == len(workloads) - 1:
            ax.set_xlabel(f"month of {cfg['year']}", color=INK_SECONDARY)
        if col == 0:
            ax.set_ylabel("MWh per month above policy A's IT", color=INK_SECONDARY)
    fig.suptitle("Monthly cooling energy and the IT energy added by warmer water", color=INK)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=len(COMPONENTS),
               frameon=False, bbox_to_anchor=(0.5, 0.05))
    caption = CAPTION.format(order=", ".join(setpoints), data_file=data_file)
    fig.text(0.5, 0.012, caption, ha="center",
             color=INK_SECONDARY, fontsize=9)
    fig.tight_layout(rect=(0, 0.1, 1, 0.97))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    return fig
