"""The README's two animated drawings, from the stored results (decisions.md D41).

    python scripts/plot_readme_figures.py          # draw both SVGs from the committed CSVs
    python scripts/plot_readme_figures.py --data   # first rewrite the CSV from the policy C dataset

digital_twin.svg: the cooling loop in three solved hours of policy C (Phoenix, inference, W32);
coolant, pump and fan speeds follow the solved values. energy_saving.svg: policy C's saving over
B W32 as better fixed setting + hourly control. The policy C dataset is not in the repository, so
reports/readme_figure_data_v1.csv keeps the three hours and the W32 hour counts.
"""

import argparse
import math

import pandas as pd

from dcct.annual.policy_c import SOLVER_FLAGS
from dcct.annual.weather import ANNUAL_CONFIG
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.pump import design_heat_W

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

BG, PANEL, EDGE, INK, MUTED = "#0a0f1c", "#121a2b", "#26334d", "#eaf1fb", "#93a4bf"
HOT, COOL, AMBER, BLUE, ORANGE = "#ff6b57", "#2fd6e8", "#ffc24b", "#5aa2ff", "#ff8a4c"
TRACK, TRAY, FAN_BLADE, MOON = "#24314b", "#1b2740", "#a9c4ea", "#cfe3ff"

W, TWIN_H, SAVING_H = 1000, 640, 600
# Coolant paths: rack to heat exchanger (loop 1), heat exchanger to outdoor cooler (loop 2).
LOOP_1 = (("M150 338H500", HOT), ("M500 394H150", COOL))
LOOP_2 = (("M600 338H790", HOT), ("M790 394H600", COOL))
PUMP_1, PUMP_2 = (322, 394, COOL), (650, 338, HOT)
GAUGE_Y, GAUGE_R = 214, 38
BAR_X, BAR_W, BAR_T0_C, BAR_T1_C = 48, 236, 20, 100  # chip temperature bar
HOT_AIR_C = 40  # above this the air over the fans is drawn red
HIGH_COOLING_W = 5000  # above this the cooling numbers are drawn amber
SAVING_X, SAVING_PX_PER_PCT = 262, 234

CSS = f"""text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;\
fill:{INK}}}.m{{fill:{MUTED}}}.b{{font-weight:700}}.e{{text-anchor:end}}.c{{text-anchor:middle}}
.eq{{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;fill:#7f93b5}}\
.p{{fill:{PANEL};stroke:{EDGE};stroke-width:1.2}}
"""
# One 18 s cycle, 6 s per scene. Without animation only the third scene shows (.s3).
TWIN_CSS = """.sc{opacity:0;animation:sc 18s linear infinite}.s3{opacity:1}\
@keyframes sc{0%{opacity:0}2.5%,31%{opacity:1}33.3%,100%{opacity:0}}
.s1{animation-delay:-.45s}.s2{animation-delay:-12.45s}.s3{animation-delay:-6.45s}
.fl{fill:none;stroke-width:5;stroke-linecap:round;stroke-dasharray:1 19;\
animation:fl linear infinite}@keyframes fl{to{stroke-dashoffset:-20}}
.pp{fill:none;stroke-width:11;stroke-linecap:round;stroke-linejoin:round;opacity:.2}\
.rot{transform-box:fill-box;transform-origin:center;animation:rot linear infinite}\
@keyframes rot{to{transform:rotate(360deg)}}
.up{animation:up 1.8s linear infinite}@keyframes up{0%{transform:translateY(8px);opacity:0}\
40%{opacity:.95}100%{transform:translateY(-14px);opacity:0}}
.pu{animation:pu 2.4s ease-in-out infinite}@keyframes pu{50%{opacity:.45}}"""
SAVING_CSS = """.g{transform-box:fill-box;transform-origin:left center;\
animation:g .9s cubic-bezier(.2,.8,.2,1) both}.in{animation:i .5s ease-out both}\
@keyframes g{from{transform:scaleX(0)}}@keyframes i{from{opacity:0}}"""
REDUCED_MOTION = "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"


def _gradient(name: str, first: str, last: str, direction: str = "") -> str:
    return (f'<linearGradient id="{name}"{direction}><stop offset="0" stop-color="{first}"/>'
            f'<stop offset="1" stop-color="{last}"/></linearGradient>')


def _glow(name: str, where: str, color: str) -> str:
    return (f'<radialGradient id="{name}" {where}><stop offset="0" stop-color="{color}" '
            f'stop-opacity=".75"/><stop offset="1" stop-color="{BG}" stop-opacity="0"/>'
            "</radialGradient>")


def _document(height: int, title: str, description: str, css: str, body: list[str]) -> str:
    """The SVG file: title and description for screen readers, styles, background, body."""
    background = "".join(f'<rect width="{W}" height="{height}" rx="16" fill="{fill}"/>'
                         for fill in (BG, "url(#gl)", "url(#gr)"))
    down = ' x1="0" x2="0" y1="0" y2="1"'
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" '
        f'height="{height}" role="img" aria-labelledby="t d"><title id="t">{title}</title>'
        f'<desc id="d">{description}</desc>',
        f"<style>{CSS}{css}{REDUCED_MOTION}</style>",
        "<defs>" + _glow("gl", 'cx=".18" cy=".45" r=".7"', "#3a1b2a")
        + _glow("gr", 'cx=".95" cy=".3" r=".6"', "#0d3a4d"),
        _gradient("cu", "#d98b55", "#a85f34", down) + _gradient("fx", "#ff5f6d", ORANGE)
        + _gradient("hr", "#3b82f6", COOL) + "</defs>",
        background, *body, "</svg>"]) + "\n"


def _text(x: float | str, y: float, content: str, size: float, cls: str = "",
          fill: str | None = None) -> str:
    return (f'<text x="{x}" y="{y}" font-size="{size}"' + (f' class="{cls}"' if cls else "")
            + (f' style="fill:{fill}"' if fill else "") + f">{content}</text>")


def _panel(x: float, y: float, w: float, h: float, rx: float) -> str:
    return f'<rect class="p" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>'


def _gauge(cx: float, share: float, color: str) -> str:
    """A half circle drawn from the left up to ``share`` of the gauge's range [0-1]."""
    angle = math.pi * (1 + share)
    x1, y1 = cx + GAUGE_R * math.cos(angle), GAUGE_Y + GAUGE_R * math.sin(angle)
    return (f'<path d="M{cx - GAUGE_R:.1f} {GAUGE_Y:.1f}A{GAUGE_R} {GAUGE_R} 0 0 1 {x1:.1f} '
            f'{y1:.1f}" fill="none" stroke="{color}" stroke-width="9" stroke-linecap="round"/>')


def _bar_px(T_C: float) -> float:
    """Length of the chip temperature bar at ``T_C`` [°C], in px."""
    return BAR_W * (T_C - BAR_T0_C) / (BAR_T1_C - BAR_T0_C)


def _rack(n_trays: int, gpus_per_tray: int) -> list[str]:
    out = [_panel(32, 112, 118, 302, 9)]
    for r in range(n_trays):
        y = 121 + r * 15.9
        out.append(f'<rect x="40" y="{y:.1f}" width="102" height="12.5" rx="2.5" fill="{TRAY}"/>')
        out += [f'<rect class="pu" style="animation-delay:-{(r * .17 + g * .31) % 2.4:.2f}s" '
                f'x="{45 + g * 17}" y="{y + 2.8:.1f}" width="13" height="7" rx="1.5" '
                f'fill="{HOT}"/>' for g in range(gpus_per_tray)]
        out += [f'<rect x="{115 + k * 12}" y="{y + 2.8:.1f}" width="8" height="7" rx="1.5" '
                f'fill="{AMBER}" opacity=".6"/>' for k in range(2)]
    return out + [_text(91, 434, "AI rack", 14, "b c"),
                  _text(91, 450, f"{n_trays} trays, {n_trays * gpus_per_tray} GPUs", 11.5, "m c")]


def _cold_plate(gpu_tdp_W: float) -> list[str]:
    x, y, pitch = 204, 146, 13.7
    copper = 'fill="url(#cu)"'
    out = [f'<path d="M150 184L186 112M150 200L186 292" stroke="{EDGE}" stroke-width="1.2" '
           f'stroke-dasharray="4 4"/>{_panel(186, 112, 232, 180, 10)}',
           _text(200, 133, "Inside one cold plate", 13, "b"),
           f'<rect x="{x}" y="{y}" width="196" height="8" rx="2" fill="#5b6b88"/>'
           f'<rect x="{x}" y="{y + 46}" width="196" height="16" {copper}/>']
    out += [f'<rect x="{x + k * pitch:.1f}" y="{y + 8}" width="4.2" height="38" {copper}/>'
            for k in range(15)]
    out += [f'<rect x="{x + 4.2 + k * pitch:.1f}" y="{y + 8}" width="9.5" height="38" '
            f'fill="{COOL}" opacity=".2"/><circle class="up" '
            f'style="animation-delay:-{(k * .53) % 1.8:.2f}s" cx="{x + 9 + k * pitch:.1f}" '
            f'cy="{y + 27}" r="2.2" fill="{COOL}"/>' for k in range(14)]
    return out + [
        f'<rect x="{x + 34}" y="{y + 62}" width="128" height="3.5" fill="#cbd5e1"/>'
        f'<rect class="pu" x="{x + 34}" y="{y + 65.5}" width="128" height="17" rx="2" '
        f'fill="{HOT}"/>',
        _text(x + 98, y + 78.5, f"GPU, {gpu_tdp_W / 1e3:.1f} kW rated", 11, "b c", "#2a0b0b"),
        _text(302, 247, "T_chip = T_coolant + P · ΣR", 12, "eq c")]


def _loops() -> list[str]:
    """Pipes, heat exchanger, outdoor cooler, pumps and chiller, without this hour's values."""
    out = [f'<path class="pp" d="{d}" stroke="{color}"/>' for d, color in LOOP_1 + LOOP_2]
    out.append(_panel(500, 312, 100, 108, 9))
    out += [f'<path d="M{514 + k * 12} 324V408" stroke="{COOL if k % 2 else HOT}" '
            'stroke-width="5" stroke-linecap="round" opacity=".85"/>' for k in range(7)]
    coil = ' gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="336" y2="396"'
    out += [_text(550, 438, "Heat exchanger", 14, "b c"),
            _text(550, 454, "Q = ε · C_min · ΔT", 11.5, "eq c"),
            _panel(790, 292, 178, 128, 9)
            + '<path d="M804 338H954V352H804V366H954V380H804V394H790" fill="none" '
            'stroke="url(#coil)" stroke-width="5" stroke-linejoin="round" opacity=".9"/>'
            f'<defs>{_gradient("coil", HOT, COOL, coil)}</defs>',
            _text(879, 438, "Outdoor cooler", 14, "b c"),
            _text(879, 454, "fan power ∝ speed³", 11.5, "eq c")]
    out += [f'<circle cx="{x}" cy="{y}" r="17" fill="{PANEL}" stroke="{color}" stroke-width="2"/>'
            for x, y, color in (PUMP_1, PUMP_2)]
    return out + [_text(322, 430, "Pump 1", 12, "b c"), _text(650, 314, "Pump 2", 12, "b c"),
                  _panel(682, 372, 76, 44, 7), _text(720, 438, "Chiller", 14, "b c")]


def _panels(gauges: list[tuple], T_j_lim_C: float) -> list[str]:
    """The optimizer panel and the four readouts, without this hour's values."""
    out = [_panel(436, 112, 322, 180, 10),
           _text(450, 133, "Optimizer: three settings, every hour", 13, "b")]
    for cx, label, *_ in gauges:
        out += [_gauge(cx, 1, TRACK), _text(cx, 240, label, 12.5, "c")]
    out.append(_text(597, 272, "fast ML model searches, physics model re-checks", 12, "m c"))
    out += [_panel(x, 474, w, 104, 10) for x, w in ((32, 268), (314, 190), (518, 246), (778, 190))]
    out += [_text(x, 498, label, 13, "m") for x, label in (
        (48, "Hottest chip"), (330, "Computing power"), (534, "Cooling power"),
        (794, "Cooling share"))]
    x_lim = BAR_X + _bar_px(T_j_lim_C)
    return out + [
        f'<rect x="{BAR_X}" y="546" width="{BAR_W}" height="8" rx="4" fill="{TRACK}"/>'
        f'<path d="M{x_lim:.1f} 540V560" stroke="{INK}" stroke-width="2"/>',
        _text(x_lim, 573, f"{T_j_lim_C} °C limit", 11, "m c")]


def _weather_icon(scene: str) -> str:
    if scene == "Cold dawn":
        icon = (f'<path d="M8-22A24 24 0 1 0 22 10A20 20 0 0 1 8-22Z" fill="{MOON}"/>'
                f'<g fill="{MOON}"><circle class="pu" cx="34" cy="-22" r="1.8"/><circle class="pu" '
                'style="animation-delay:-1s" cx="42" cy="0" r="1.4"/></g>')
    elif scene == "Mild noon":
        icon = (f'<circle cx="10" cy="-8" r="15" fill="{AMBER}"/><path d="M-20 18a11 11 0 0 1 '
                '3-21a15 15 0 0 1 28-2a11 11 0 0 1 11 23z" fill="#c9d6ea"/>')
    else:
        rays = "".join(f'<path d="M0-24V-31" transform="rotate({q})"/>' for q in range(0, 360, 45))
        icon = (f'<circle class="pu" r="30" fill="{AMBER}" opacity=".25"/><circle r="17" '
                f'fill="{AMBER}"/><g class="rot" style="animation-duration:24s" stroke="{AMBER}" '
                f'stroke-width="3.5" stroke-linecap="round">{rays}</g>')
    return f'<g transform="translate(812 150)">{icon}</g>'


def _fans(s_fan: float, T_amb_C: float) -> list[str]:
    """Three fans; blade speed and rising air follow the solved fan speed."""
    turn_s, rise_s = .55 / max(s_fan, .05), max(.9, 1.1 / max(s_fan, .2))
    air = HOT if T_amb_C > HOT_AIR_C else AMBER
    out = []
    for k in range(3):
        cx = 823 + k * 56
        out += [f'<path class="up" style="animation-duration:{rise_s:.2f}s;'
                f'animation-delay:-{j * .4 + k * .23:.2f}s" d="M{cx - 14 + j * 14} 262v-16" '
                f'stroke="{air}" stroke-width="3" stroke-linecap="round" opacity=".7"/>'
                for j in range(3)]
        blades = "".join(f'<ellipse cx="{cx}" cy="281.5" rx="4.8" ry="9" fill="{FAN_BLADE}" '
                         f'transform="rotate({q} {cx} 292)"/>' for q in (0, 120, 240))
        out.append(f'<circle cx="{cx}" cy="292" r="22" fill="{PANEL}" stroke="{EDGE}" '
                   f'stroke-width="1.5"/><g class="rot" style="animation-duration:{turn_s:.2f}s">'
                   f'<circle cx="{cx}" cy="292" r="19" fill="none"/>{blades}</g>'
                   f'<circle cx="{cx}" cy="292" r="3" fill="{INK}"/>')
    return out + [_text(879, 413, f"fans {100 * s_fan:.0f} %", 12.5, "b c")]


def _pump(place: tuple[int, int, str], speed: float) -> str:
    x, y, color = place
    blades = "".join(f'<path d="M{x} {y}q7-3 4-12" fill="none" stroke="{color}" '
                     f'stroke-width="3.2" stroke-linecap="round" transform="rotate({q} {x} {y})"/>'
                     for q in range(0, 360, 72))
    return (f'<circle cx="{x}" cy="{y}" r="15.5" fill="{PANEL}"/><g class="rot" '
            f'style="animation-duration:{.5 / speed:.2f}s"><circle cx="{x}" cy="{y}" r="14" '
            f'fill="none"/>{blades}</g>')


def _chiller(on: bool) -> list[str]:
    fill, edge, width, lamp, pulse = (("#17405a", COOL, 2, "#5dffb0", 'class="pu" ') if on
                                      else (PANEL, EDGE, 1.2, "#4a5875", ""))
    return [f'<rect x="682" y="372" width="76" height="44" rx="7" fill="{fill}" stroke="{edge}" '
            f'stroke-width="{width}"/><circle {pulse}cx="698" cy="394" r="5" fill="{lamp}"/>',
            _text(728, 399, "ON" if on else "OFF", 14, "b c", INK if on else MUTED)]


def _flow(r: pd.Series) -> list[str]:
    """Moving coolant, pumps, chiller and loop temperatures; speeds follow the solved flows."""
    period_1_s, period_2_s = 1.1 * 140 / r.V_tcs_lpm, 1.1 * 100 / r.V_fws_lpm
    out = [f'<path class="fl" style="animation-duration:{period:.2f}s" d="{d}" stroke="{color}"/>'
           for loop, period in ((LOOP_1, period_1_s), (LOOP_2, period_2_s)) for d, color in loop]
    out += [_pump(PUMP_1, r.s_tcs), _pump(PUMP_2, r.V_fws_frac), *_chiller(r.W_chiller_W > 0)]
    return out + [_text(238, 326, f"{r.T_tcs_ret:.0f} °C", 15, "b c", HOT),
                  _text(238, 382, f"{r.T_tcs_sup:.0f} °C", 15, "b c", COOL),
                  _text(420, 326, f"{r.V_tcs_lpm:.0f} L/min", 13, "m c"),
                  _text(728, 326, f"{r.T_fws_ret:.0f} °C", 15, "b c", HOT),
                  _text(642, 382, f"{r.T_fws_set:.0f} °C", 15, "b c", COOL),
                  _text(302, 274, f"{r.T_j_max:.0f} °C chip", 17, "b c", HOT)]


def _readouts(r: pd.Series, gauges: list[tuple]) -> list[str]:
    out = []
    for cx, _, column, lo, hi, scale, unit in gauges:
        share = max(.02, min(1, (r[column] - lo) / (hi - lo)))
        out += [_gauge(cx, share, BLUE),
                _text(cx, 212, f"{scale * r[column]:.0f} {unit}", 17, "b c")]
    color = AMBER if r.P_cool_W > HIGH_COOLING_W else COOL
    pumps_kW = (r.W_pump_tcs_W + r.W_pump_fws_W) / 1e3
    return out + [
        _text(48, 533, f"{r.T_j_max:.0f} °C", 27, "b"),
        f'<rect x="{BAR_X}" y="546" width="{_bar_px(r.T_j_max):.1f}" height="8" rx="4" '
        'fill="url(#fx)"/>',
        _text(330, 540, f"{r.P_IT_W / 1e3:.0f} kW", 29, "b"),
        _text(330, 564, f"{100 * r.u:.0f} % GPU load", 12.5, "m"),
        _text(534, 540, f"{r.P_cool_W / 1e3:.1f} kW", 29, "b", color),
        _text(534, 564, f"chiller {r.W_chiller_W / 1e3:.1f} · fans {r.W_fan_W / 1e3:.1f} · "
                        f"pumps {pumps_kW:.1f}", 12.5, "m"),
        _text(794, 540, f"{100 * r.P_cool_W / r.P_total_W:.1f} %", 29, "b", color),
        _text(794, 564, "of all power used", 12.5, "m")]


def _scene(i: int, r: pd.Series, gauges: list[tuple]) -> list[str]:
    """Everything that changes with the hour; ``i`` counts from 0."""
    when = pd.Timestamp(r.time_local)
    color = {"Cold dawn": COOL, "Mild noon": INK, "Extreme heat": AMBER}[r.scene]
    return [f'<g class="sc s{i + 1}">', _text(968, 46, r.scene, 22, "b e", color),
            _text(968, 70, f"{when.day} {when:%B}, {when:%H:%M}", 14.5, "m e"),
            *(f'<circle cx="{936 + k * 14}" cy="87" r="3.5" fill="{INK if k == i else EDGE}"/>'
              for k in range(len(HOURS))),
            _weather_icon(r.scene), _text(968, 152, f"{r.T_amb:.1f} °C", 26, "b e"),
            _text(968, 172, "outside air", 12.5, "m e"),
            *_fans(r.s_fan, r.T_amb), *_flow(r), *_readouts(r, gauges), "</g>"]


def twin_svg(hours: pd.DataFrame, cfg: dict, bounds: dict, year: int) -> str:
    """The cooling loop, cycling through the three hours of ``readme_figure_data_v1.csv``.

    Args:
        hours: one row per scene, units as in the policy C dataset (°C, L/min, W).
        cfg: ``reference_rack.json``.
        bounds: ``sampling_bounds.json``, the optimizer's box; its ranges are the gauges' scales.
        year: weather year.
    """
    water_max_C = cfg["constraints"]["w_class_limits_C"][CASE["w_class"]]
    gauges = [(492, "Water temp", "T_fws_set", bounds["T_fws_set"]["min"], water_max_C, 1, "°C"),
              *((cx, label, name, bounds[name]["min"], bounds[name]["max"], 100, "%")
                for cx, label, name in ((597, "Chip pump", "s_tcs"),
                                        (702, "Water flow", "V_fws_frac")))]
    body = [_text(32, 46, "Digital twin: from AI chip to outdoor air", 27, "b"),
            _text(32, 70, "One rack, solved by the physics model. Settings chosen by the "
                          "optimizer, hour by hour.", 14.5, "m"),
            *_rack(cfg["n_trays"], cfg["gpus_per_tray"]), *_cold_plate(cfg["gpu_tdp_W"]),
            *_loops(), *_panels(gauges, cfg["T_j_lim_C"]),
            _text(32, 612, f"Three real hours of {year} weather in Phoenix (AI inference, "
                           f"{CASE['w_class']}), from the full-year run. Model estimates, not "
                           "measurements.", 12.5, "m")]
    for i, (_, r) in enumerate(hours.iterrows()):
        body += _scene(i, r, gauges)
    return _document(
        TWIN_H, "Digital twin of liquid cooling for an AI rack",
        "Coolant flows from the chips through a heat exchanger to an outdoor cooler. The diagram "
        "cycles through three solved hours in Phoenix: a cold dawn, a mild noon and extreme heat.",
        TWIN_CSS, body)


def _saving_bar(r: pd.Series, y: float, start_s: float, track_px: float, named: bool) -> list[str]:
    """One case: better fixed setting, then hourly control; ``named`` writes the parts' names."""
    x, fixed, hourly = (SAVING_X, r.from_fixed_pct * SAVING_PX_PER_PCT,
                        r.from_hourly_pct * SAVING_PX_PER_PCT)
    names = (_text(f"{x + fixed / 2:.1f}", y + 22, "better fixed setting", 14.5, "b c", "#22090a")
             + _text(f"{x + fixed + hourly / 2:.1f}", y + 22, "hourly control", 14.5, "b c",
                     "#04121f")) if named else ""
    return [_text(x - 14, y + 22, f"AI {r.workload}", 14.5, "e"),
            f'<rect x="{x}" y="{y}" width="{track_px:.1f}" height="33" rx="6" fill="#141d30"/>',
            f'<rect class="g" style="animation-delay:{start_s:.2f}s" x="{x}" y="{y}" '
            f'width="{fixed - 1.5:.1f}" height="33" rx="5" fill="url(#fx)"/>'
            f'<rect class="g" style="animation-delay:{start_s + .6:.2f}s" '
            f'x="{x + fixed + 1.5:.1f}" y="{y}" width="{hourly - 1.5:.1f}" height="33" rx="5" '
            'fill="url(#hr)"/>',
            f'<g class="in" style="animation-delay:{start_s + 1.2:.2f}s">'
            + _text(f"{x + fixed + hourly + 12:.1f}", y + 24, f"{r.saving_pct:.1f} %", 21, "b")
            + names + "</g>"]


def _cards(pct: pd.Series, MWh: pd.Series, n_hours: int, n_over: int) -> list[str]:
    cards = [(f"{pct.min():.1f}–{pct.max():.1f} %", "less total energy", ORANGE),
             (f"{MWh.min():.0f}–{MWh.max():.0f} MWh", "saved per rack, per year", BLUE),
             (f"{n_over} hours", f"over a limit, of {n_hours:,} modelled", COOL)]
    return [f'<g class="in" style="animation-delay:{.2 + i * .2:.1f}s">'
            + _panel(x, 92, 300, 88, 12)
            + f'<rect x="{x}" y="106" width="4" height="60" rx="2" fill="{color}"/>'
            + _text(x + 22, 134, number, 33, "b", color) + _text(x + 22, 163, label, 14.5) + "</g>"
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
    body = [_text(32, 46, title, 27, "b"),
            _text(32, 70, f"Modelled saving over one year against a fixed {T_B_C:.0f} °C water "
                          "setting", 14.5, "m"),
            *_cards(pct, d["saving_MWh"], counts.W32_hours, counts.W32_hours_over_a_limit)]
    y, start_s = 212, .7
    for i, (site, (name, climate)) in enumerate(SITES.items()):
        body += [_text(32, y + 38, name, 21, "b"), _text(32, y + 59, climate, 14, "m")]
        for j, workload in enumerate(("inference", "training")):
            body += _saving_bar(d.loc[(site, workload)], y, start_s,
                                pct.max() * SAVING_PX_PER_PCT, named=i == j == 0)
            y, start_s = y + 41, start_s + .18
        y += 30
    body.append(_text(32, SAVING_H - 20, f"One {rack_kW:.0f} kW rack, {year} weather, "
                      f"{CASE['w_class']} water class. Model estimates, not measurements.", 12.5,
                      "m"))
    return _document(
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
