"""The README's two animated drawings, from the stored results (decisions.md D41).

    python scripts/plot_readme_figures.py          # draw both SVGs from the committed CSVs
    python scripts/plot_readme_figures.py --data   # first rewrite the CSV from the policy C dataset

digital_twin.svg: the cooling loop in three solved hours of policy C (Phoenix, inference, W32);
coolant, pump and fan speeds follow the solved values. energy_saving.svg: policy C's saving over
B W32 as better fixed setting + hourly control. The policy C dataset is not in the repository, so
reports/readme_figure_data_v1.csv keeps the three hours and the W32 hour counts.
"""

import argparse

import pandas as pd

from dcct.annual.policy_c import SOLVER_FLAGS
from dcct.annual.weather import ANNUAL_CONFIG
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.pump import design_heat_W
from dcct.viz.twin import (
    AMBER,
    BLUE,
    COOL,
    EDGE,
    INK,
    MOTION_CSS,
    ORANGE,
    TWIN_H,
    document,
    gauge_specs,
    hour_values,
    panel,
    still_parts,
    text,
)

DATASET = REPO_ROOT / "data" / "generated" / "policy_c_v2.parquet"
DATA_CSV = REPO_ROOT / "reports" / "readme_figure_data_v1.csv"
SPLIT_CSV = REPO_ROOT / "reports" / "best_fixed_v1.csv"
BOUNDS_CONFIG = REPO_ROOT / "config" / "sampling_bounds.json"
FIGURES = REPO_ROOT / "reports" / "figures"

CASE = {"site": "phoenix", "workload": "inference", "w_class": "W32"}
HOURS = {"Cold dawn": "2025-01-22 06:00", "Mild noon": "2025-02-19 12:00",
         "Extreme heat": "2025-07-09 16:00"}
COLUMNS = ["T_amb", "u", "T_fws_set", "s_tcs", "V_fws_frac", "T_j_max", "T_tcs_sup", "T_tcs_ret",
           "T_fws_ret", "V_tcs_lpm", "V_fws_lpm", "s_fan", "P_IT_W", "W_pump_tcs_W",
           "W_pump_fws_W", "W_fan_W", "W_chiller_W", "P_cool_W", "P_total_W"]
SITES = {"phoenix": ("Phoenix", "hot, dry"), "ashburn": ("Ashburn", "humid"),
         "dublin": ("Dublin", "cool")}

SAVING_H = 600
SAVING_X, SAVING_PX_PER_PCT = 262, 234

# One 18 s cycle, 6 s per scene. Without animation only the third scene shows (.s3).
SCENE_CSS = """.sc{opacity:0;animation:sc 18s linear infinite}.s3{opacity:1}\
@keyframes sc{0%{opacity:0}2.5%,31%{opacity:1}33.3%,100%{opacity:0}}
.s1{animation-delay:-.45s}.s2{animation-delay:-12.45s}.s3{animation-delay:-6.45s}
"""
SAVING_CSS = """.g{transform-box:fill-box;transform-origin:left center;\
animation:g .9s cubic-bezier(.2,.8,.2,1) both}.in{animation:i .5s ease-out both}\
@keyframes g{from{transform:scaleX(0)}}@keyframes i{from{opacity:0}}"""


def _scene(i: int, r: pd.Series, gauges: list[tuple]) -> list[str]:
    """Everything that changes with the hour; ``i`` counts from 0."""
    when = pd.Timestamp(r.time_local)
    color = {"Cold dawn": COOL, "Mild noon": INK, "Extreme heat": AMBER}[r.scene]
    return [f'<g class="sc s{i + 1}">', text(968, 46, r.scene, 22, "b e", color),
            text(968, 70, f"{when.day} {when:%B}, {when:%H:%M}", 14.5, "m e"),
            *(f'<circle cx="{936 + k * 14}" cy="87" r="3.5" fill="{INK if k == i else EDGE}"/>'
              for k in range(len(HOURS))),
            *hour_values(r, gauges, r.scene), "</g>"]


def twin_svg(hours: pd.DataFrame, cfg: dict, bounds: dict, year: int) -> str:
    """The cooling loop, cycling through the three hours of ``readme_figure_data_v1.csv``.

    Args:
        hours: one row per scene, units as in the policy C dataset (°C, L/min, W).
        cfg: ``reference_rack.json``.
        bounds: ``sampling_bounds.json``, the optimizer's box; its ranges are the gauges' scales.
        year: weather year.
    """
    water_max_C = cfg["constraints"]["w_class_limits_C"][CASE["w_class"]]
    gauges = gauge_specs(water_max_C, bounds)
    body = [text(32, 46, "Digital twin: from AI chip to outdoor air", 27, "b"),
            text(32, 70, "One rack, solved by the physics model. Settings chosen by the "
                          "optimizer, hour by hour.", 14.5, "m"),
            *still_parts(cfg, gauges, "Optimizer: three settings, every hour",
                         "fast ML model searches, physics model re-checks"),
            text(32, 612, f"Three real hours of {year} weather in Phoenix (AI inference, "
                           f"{CASE['w_class']}), from the full-year run. Model estimates, not "
                           "measurements.", 12.5, "m")]
    for i, (_, r) in enumerate(hours.iterrows()):
        body += _scene(i, r, gauges)
    return document(
        TWIN_H, "Digital twin of liquid cooling for an AI rack",
        "Coolant flows from the chips through a heat exchanger to an outdoor cooler. The diagram "
        "cycles through three solved hours in Phoenix: a cold dawn, a mild noon and extreme heat.",
        SCENE_CSS + MOTION_CSS, body)


def _saving_bar(r: pd.Series, y: float, start_s: float, track_px: float, named: bool) -> list[str]:
    """One case: better fixed setting, then hourly control; ``named`` writes the parts' names."""
    x, fixed, hourly = (SAVING_X, r.from_fixed_pct * SAVING_PX_PER_PCT,
                        r.from_hourly_pct * SAVING_PX_PER_PCT)
    names = (text(f"{x + fixed / 2:.1f}", y + 22, "better fixed setting", 14.5, "b c", "#22090a")
             + text(f"{x + fixed + hourly / 2:.1f}", y + 22, "hourly control", 14.5, "b c",
                     "#04121f")) if named else ""
    return [text(x - 14, y + 22, f"AI {r.workload}", 14.5, "e"),
            f'<rect x="{x}" y="{y}" width="{track_px:.1f}" height="33" rx="6" fill="#141d30"/>',
            f'<rect class="g" style="animation-delay:{start_s:.2f}s" x="{x}" y="{y}" '
            f'width="{fixed - 1.5:.1f}" height="33" rx="5" fill="url(#fx)"/>'
            f'<rect class="g" style="animation-delay:{start_s + .6:.2f}s" '
            f'x="{x + fixed + 1.5:.1f}" y="{y}" width="{hourly - 1.5:.1f}" height="33" rx="5" '
            'fill="url(#hr)"/>',
            f'<g class="in" style="animation-delay:{start_s + 1.2:.2f}s">'
            + text(f"{x + fixed + hourly + 12:.1f}", y + 24, f"{r.saving_pct:.1f} %", 21, "b")
            + names + "</g>"]


def _cards(pct: pd.Series, MWh: pd.Series, n_hours: int, n_over: int) -> list[str]:
    cards = [(f"{pct.min():.1f}–{pct.max():.1f} %", "less total energy", ORANGE),
             (f"{MWh.min():.0f}–{MWh.max():.0f} MWh", "saved per rack, per year", BLUE),
             (f"{n_over} hours", f"over a limit, of {n_hours:,} modelled", COOL)]
    return [f'<g class="in" style="animation-delay:{.2 + i * .2:.1f}s">'
            + panel(x, 92, 300, 88, 12)
            + f'<rect x="{x}" y="106" width="4" height="60" rx="2" fill="{color}"/>'
            + text(x + 22, 134, number, 33, "b", color) + text(x + 22, 163, label, 14.5) + "</g>"
            for i, (x, (number, label, color)) in enumerate(zip((32, 350, 668), cards,
                                                                strict=True))]


def saving_svg(split: pd.DataFrame, hours: pd.DataFrame, rack_kW: float, T_B_C: float, year: int
               ) -> str:
    """Policy C's W32 saving over B W32, in % of B's annual IT + cooling energy.

    Args:
        split: ``best_fixed_v1.csv``.
        hours: ``readme_figure_data_v1.csv``, for the W32 hour counts.
        rack_kW: design heat [kW].
        T_B_C: policy B's facility water [°C].
        year: weather year.
    """
    d = split[split["w_class"] == CASE["w_class"]].set_index(["site", "workload"], drop=False)
    pct, counts = d["saving_pct"], hours.iloc[0]
    title = "Smarter cooling settings cut an AI rack's energy use"
    body = [text(32, 46, title, 27, "b"),
            text(32, 70, f"Modelled saving over one year against a fixed {T_B_C:.0f} °C water "
                          "setting", 14.5, "m"),
            *_cards(pct, d["saving_MWh"], counts.W32_hours, counts.W32_hours_over_a_limit)]
    y, start_s = 212, .7
    for i, (site, (name, climate)) in enumerate(SITES.items()):
        body += [text(32, y + 38, name, 21, "b"), text(32, y + 59, climate, 14, "m")]
        for j, workload in enumerate(("inference", "training")):
            body += _saving_bar(d.loc[(site, workload)], y, start_s,
                                pct.max() * SAVING_PX_PER_PCT, named=i == j == 0)
            y, start_s = y + 41, start_s + .18
        y += 30
    body.append(text(32, SAVING_H - 20, f"One {rack_kW:.0f} kW rack, {year} weather, "
                      f"{CASE['w_class']} water class. Model estimates, not measurements.", 12.5,
                      "m"))
    return document(
        SAVING_H, title,
        f"Modelled yearly saving of {pct.min():.1f} to {pct.max():.1f} % against a fixed "
        f"{T_B_C:.0f} degree water setting, in Phoenix, Ashburn and Dublin.", SAVING_CSS, body)


def figure_data(hourly: pd.DataFrame) -> pd.DataFrame:
    """The three hours, and the W32 hours modelled and over any limit (C2 from the dew point).

    Args:
        hourly: ``policy_c_v2.parquet``.
    """
    w32 = hourly[hourly["w_class"] == CASE["w_class"]]
    over = (w32[[*SOLVER_FLAGS, "C2_uncontrolled"]] != 0).any(axis=1)  # NaN counts as over
    case = w32[(w32["site"] == CASE["site"]) & (w32["workload"] == CASE["workload"])]
    rows = case.set_index("time_local").loc[pd.to_datetime(list(HOURS.values()))].reset_index()
    return rows.assign(scene=list(HOURS), W32_hours=len(w32), W32_hours_over_a_limit=over.sum())[
        ["scene", *CASE, "time_local", *COLUMNS, "W32_hours", "W32_hours_over_a_limit"]]


def drawings() -> dict[str, str]:
    """Both SVGs from the committed tables, by file name."""
    hours, split = pd.read_csv(DATA_CSV), pd.read_csv(SPLIT_CSV)
    cfg, annual = load_config(), load_config(ANNUAL_CONFIG)
    T_B_C = (cfg["constraints"]["w_class_limits_C"][CASE["w_class"]]
             + annual["policies"]["B_offset_K"])
    return {"digital_twin.svg": twin_svg(hours, cfg, load_config(BOUNDS_CONFIG), annual["year"]),
            "energy_saving.svg": saving_svg(split, hours, design_heat_W(cfg) / 1000, T_B_C,
                                            annual["year"])}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", action="store_true",
                        help=f"rewrite {DATA_CSV.name} from {DATASET.name} first")
    if parser.parse_args().data:
        figure_data(pd.read_parquet(DATASET)).to_csv(DATA_CSV, index=False, lineterminator="\n")
        print(DATA_CSV)
    FIGURES.mkdir(parents=True, exist_ok=True)
    for name, svg in drawings().items():
        (FIGURES / name).write_text(svg, encoding="utf-8", newline="\n")
        print(FIGURES / name)


if __name__ == "__main__":
    main()
