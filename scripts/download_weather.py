"""Download and check the annual weather inputs (SPEC §12; decisions.md D28).

Fetches ERA5 hourly T and RH for each site of ``config/annual.json`` (Open-Meteo archive, local
standard time), caches them in data/weather/ (gitignored) with a provenance sidecar, then prints
the range report (hours outside the dataset range, room-humidity clipping) and writes
reports/figures/annual_inputs.png. A cached site is not downloaded again unless ``--force``.

    python scripts/download_weather.py [--force] [--sites phoenix dublin]
"""

import argparse
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from dcct.annual.weather import (  # noqa: E402
    ANNUAL_CONFIG,
    csv_path,
    download_weather,
    hour_of_day,
    load_weather,
    range_summary,
)
from dcct.annual.workload import PROFILES, workload_profile  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.constraints import dew_point  # noqa: E402

FIG_PATH = REPO_ROOT / "reports" / "figures" / "annual_inputs.png"
SAMPLING_BOUNDS = REPO_ROOT / "config" / "sampling_bounds.json"
COLORS = ("#257de0", "#f47230", "#00b894")  # one per site; palette of run_sensitivity.py
INK = "#191919"
SAMPLE_WEEK_HOURS = 168


def report_table(summaries: dict[str, dict], cfg: dict) -> str:
    """Markdown table of the per-site range report (pasted into decisions.md D28)."""
    rc = cfg["range_check"]
    head = (f"| Site | T_amb min / mean / max [°C] | h < {rc['T_amb_min_C']:g} °C | "
            f"h > {rc['T_amb_max_C']:g} °C | h > {rc['T_hot_threshold_C']:g} °C | "
            "h RH_room > cap | h room dew > room T | max dew point [°C] |")
    lines = [head, "|---|---|---|---|---|---|---|---|"]
    for site, s in summaries.items():
        temps = f"{s['T_min_C']:.1f} / {s['T_mean_C']:.1f} / {s['T_max_C']:.1f}"
        lines.append(f"| {cfg['sites'][site]['label']} | {temps} | {s['hours_T_below_range']} | "
                     f"{s['hours_T_above_range']} | {s['hours_T_above_hot']} | "
                     f"{s['hours_RH_capped']} | {s['hours_room_dew_above_room_T']} | "
                     f"{s['T_dew_max_C']:.1f} |")
    return "\n".join(lines)


def plot(frames: dict[str, pd.DataFrame], cfg: dict, rack_cfg: dict) -> None:
    """Monthly T_amb and room dew point per site, and one sample week of both workload profiles."""
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6))
    months = range(1, 13)
    for (site, df), color in zip(frames.items(), COLORS, strict=False):
        label = cfg["sites"][site]["label"]
        month = df["time_local"].dt.month
        q = df.groupby(month)["T_amb"].quantile([0.05, 0.5, 0.95]).unstack()
        axes[0].plot(months, q[0.5], color=color, lw=2, label=label)
        axes[0].fill_between(months, q[0.05], q[0.95], color=color, alpha=0.15, lw=0)
        axes[1].plot(months, df.groupby(month)["T_dew_C"].mean(), color=color, lw=2, label=label)
    rc, room = cfg["range_check"], rack_cfg["room"]
    for y in (rc["T_amb_min_C"], rc["T_amb_max_C"]):
        axes[0].axhline(y, color=INK, ls="--", lw=1)
    cap_dew = dew_point(room["T_room_C"], room["RH_room_max"], rack_cfg)
    lowest_c2 = (load_config(SAMPLING_BOUNDS)["T_fws_set"]["min"] + rack_cfg["cdu_approach_K"]
                 - rack_cfg["constraints"]["dew_margin_K"])
    axes[1].axhline(cap_dew, color=INK, ls="--", lw=1)
    axes[1].axhline(lowest_c2, color=INK, ls=":", lw=1)
    axes[1].text(12.4, cap_dew, "controlled cap (RH 0.70)", va="bottom", ha="right", fontsize=8)
    axes[1].text(12.4, lowest_c2 - 0.4, "lowest dew point C2 can bind at", va="top", ha="right",
                 fontsize=8)
    axes[0].set(title="Outdoor dry bulb, monthly median and 5–95 % band\n(dashed: dataset range)",
                ylabel="T_amb [°C]", xlabel="month of 2025")
    axes[1].set(title="Room dew point = outdoor dew point\n(uncontrolled), monthly mean",
                ylabel="T_dew [°C]", xlabel="month of 2025")
    first = next(iter(frames.values()))
    hours = hour_of_day(first)[:SAMPLE_WEEK_HOURS]
    for name, color in zip(PROFILES, (COLORS[0], COLORS[1]), strict=True):
        axes[2].plot(range(SAMPLE_WEEK_HOURS), workload_profile(name, hour_of_day(first), cfg)
                     [:SAMPLE_WEEK_HOURS], color=color, lw=1.2, label=name)
    axes[2].set(title=f"GPU utilisation, first week (starts at {hours[0]:02d}:00 local)",
                ylabel="u [-]", xlabel="hour of the week", ylim=(0, 1.05))
    for ax in axes:
        ax.grid(alpha=0.25)
        ax.legend(frameon=False, fontsize=9)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    fig.tight_layout()
    FIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_PATH, dpi=150)
    plt.close(fig)


def main() -> None:
    """Download (or reuse) every site, print the range report, write the figure."""
    cfg, rack_cfg = load_config(ANNUAL_CONFIG), load_config()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    sites = list(cfg["sites"])
    parser.add_argument("--sites", nargs="+", choices=sites, default=sites)
    args = parser.parse_args()
    frames, summaries = {}, {}
    for site in args.sites:
        status = download_weather(site, cfg, force=args.force)
        side = json.loads(csv_path(site, cfg).with_suffix(".json").read_text())
        frames[site] = load_weather(site, cfg, rack_cfg)
        summaries[site] = range_summary(frames[site], cfg)
        print(f"{site}: {status}; grid cell ({side['grid_latitude']}, {side['grid_longitude']}), "
              f"elevation {side['grid_elevation_m']} m; downloaded {side['download_date_utc']}; "
              f"sha256 {side['csv_sha256'][:16]}…")
    print("\n" + report_table(summaries, cfg))
    print("\nT_amb outside the dataset range is surrogate extrapolation in Week 4. RH_room is not "
          "a surrogate input (D28); 'cap' = the controlled scenario's RH_room_max.")
    plot(frames, cfg, rack_cfg)
    print(f"Figure: {FIG_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
