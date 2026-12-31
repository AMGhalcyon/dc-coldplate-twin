"""The animated drawing of the cooling loop, for the README figure (D41) and the app (D43).

Plain SVG strings of solved values; no equation is computed here. ``scripts/plot_readme_figures.py``
draws three stored hours with it, ``live_svg`` one solved point.
"""

import math

import pandas as pd

BG, PANEL, EDGE, INK, MUTED = "#0a0f1c", "#121a2b", "#26334d", "#eaf1fb", "#93a4bf"
HOT, COOL, AMBER, BLUE, ORANGE = "#ff6b57", "#2fd6e8", "#ffc24b", "#5aa2ff", "#ff8a4c"
TRACK, TRAY, FAN_BLADE, MOON = "#24314b", "#1b2740", "#a9c4ea", "#cfe3ff"

W, TWIN_H = 1000, 640
# Coolant paths: rack to heat exchanger (loop 1), heat exchanger to outdoor cooler (loop 2).
LOOP_1 = (("M150 338H500", HOT), ("M500 394H150", COOL))
LOOP_2 = (("M600 338H790", HOT), ("M790 394H600", COOL))
PUMP_1, PUMP_2 = (322, 394, COOL), (650, 338, HOT)
GAUGE_Y, GAUGE_R = 214, 38
BAR_X, BAR_W, BAR_T0_C, BAR_T1_C = 48, 236, 20, 100  # chip temperature bar
HOT_AIR_C = 40  # above this the air over the fans is drawn red
HIGH_COOLING_W = 5000  # above this the cooling numbers are drawn amber

CSS = f"""text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;\
fill:{INK}}}.m{{fill:{MUTED}}}.b{{font-weight:700}}.e{{text-anchor:end}}.c{{text-anchor:middle}}
.eq{{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;fill:#7f93b5}}\
.p{{fill:{PANEL};stroke:{EDGE};stroke-width:1.2}}
"""
# Flows, pumps, fans, rising air and GPUs.
MOTION_CSS = """.fl{fill:none;stroke-width:5;stroke-linecap:round;stroke-dasharray:1 19;\
animation:fl linear infinite}@keyframes fl{to{stroke-dashoffset:-20}}
.pp{fill:none;stroke-width:11;stroke-linecap:round;stroke-linejoin:round;opacity:.2}\
.rot{transform-box:fill-box;transform-origin:center;animation:rot linear infinite}\
@keyframes rot{to{transform:rotate(360deg)}}
.up{animation:up 1.8s linear infinite}@keyframes up{0%{transform:translateY(8px);opacity:0}\
40%{opacity:.95}100%{transform:translateY(-14px);opacity:0}}
.pu{animation:pu 2.4s ease-in-out infinite}@keyframes pu{50%{opacity:.45}}"""
REDUCED_MOTION = "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"


def _gradient(name: str, first: str, last: str, direction: str = "") -> str:
    return (f'<linearGradient id="{name}"{direction}><stop offset="0" stop-color="{first}"/>'
            f'<stop offset="1" stop-color="{last}"/></linearGradient>')


def _glow(name: str, where: str, color: str) -> str:
    return (f'<radialGradient id="{name}" {where}><stop offset="0" stop-color="{color}" '
            f'stop-opacity=".75"/><stop offset="1" stop-color="{BG}" stop-opacity="0"/>'
            "</radialGradient>")


def document(height: int, title: str, description: str, css: str, body: list[str]) -> str:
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


def text(x: float | str, y: float, content: str, size: float, cls: str = "",
          fill: str | None = None) -> str:
    return (f'<text x="{x}" y="{y}" font-size="{size}"' + (f' class="{cls}"' if cls else "")
            + (f' style="fill:{fill}"' if fill else "") + f">{content}</text>")


def panel(x: float, y: float, w: float, h: float, rx: float) -> str:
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
    out = [panel(32, 112, 118, 302, 9)]
    for r in range(n_trays):
        y = 121 + r * 15.9
        out.append(f'<rect x="40" y="{y:.1f}" width="102" height="12.5" rx="2.5" fill="{TRAY}"/>')
        out += [f'<rect class="pu" style="animation-delay:-{(r * .17 + g * .31) % 2.4:.2f}s" '
                f'x="{45 + g * 17}" y="{y + 2.8:.1f}" width="13" height="7" rx="1.5" '
                f'fill="{HOT}"/>' for g in range(gpus_per_tray)]
        out += [f'<rect x="{115 + k * 12}" y="{y + 2.8:.1f}" width="8" height="7" rx="1.5" '
                f'fill="{AMBER}" opacity=".6"/>' for k in range(2)]
    return out + [text(91, 434, "AI rack", 14, "b c"),
                  text(91, 450, f"{n_trays} trays, {n_trays * gpus_per_tray} GPUs", 11.5, "m c")]


def _cold_plate(gpu_tdp_W: float) -> list[str]:
    x, y, pitch = 204, 146, 13.7
    copper = 'fill="url(#cu)"'
    out = [f'<path d="M150 184L186 112M150 200L186 292" stroke="{EDGE}" stroke-width="1.2" '
           f'stroke-dasharray="4 4"/>{panel(186, 112, 232, 180, 10)}',
           text(200, 133, "Inside one cold plate", 13, "b"),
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
        text(x + 98, y + 78.5, f"GPU, {gpu_tdp_W / 1e3:.1f} kW rated", 11, "b c", "#2a0b0b"),
        text(302, 247, "T_chip = T_coolant + P · ΣR", 12, "eq c")]


def _loops() -> list[str]:
    """Pipes, heat exchanger, outdoor cooler, pumps and chiller, without this hour's values."""
    out = [f'<path class="pp" d="{d}" stroke="{color}"/>' for d, color in LOOP_1 + LOOP_2]
    out.append(panel(500, 312, 100, 108, 9))
    out += [f'<path d="M{514 + k * 12} 324V408" stroke="{COOL if k % 2 else HOT}" '
            'stroke-width="5" stroke-linecap="round" opacity=".85"/>' for k in range(7)]
    coil = ' gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="336" y2="396"'
    out += [text(550, 438, "Heat exchanger", 14, "b c"),
            text(550, 454, "Q = ε · C_min · ΔT", 11.5, "eq c"),
            panel(790, 292, 178, 128, 9)
            + '<path d="M804 338H954V352H804V366H954V380H804V394H790" fill="none" '
            'stroke="url(#coil)" stroke-width="5" stroke-linejoin="round" opacity=".9"/>'
            f'<defs>{_gradient("coil", HOT, COOL, coil)}</defs>',
            text(879, 438, "Outdoor cooler", 14, "b c"),
            text(879, 454, "fan power ∝ speed³", 11.5, "eq c")]
    out += [f'<circle cx="{x}" cy="{y}" r="17" fill="{PANEL}" stroke="{color}" stroke-width="2"/>'
            for x, y, color in (PUMP_1, PUMP_2)]
    return out + [text(322, 430, "Pump 1", 12, "b c"), text(650, 314, "Pump 2", 12, "b c"),
                  panel(682, 372, 76, 44, 7), text(720, 438, "Chiller", 14, "b c")]


def _panels(gauges: list[tuple], T_j_lim_C: float, title: str, note: str) -> list[str]:
    """The optimizer panel and the four readouts, without this hour's values."""
    out = [panel(436, 112, 322, 180, 10),
           text(450, 133, title, 13, "b")]
    for cx, label, *_ in gauges:
        out += [_gauge(cx, 1, TRACK), text(cx, 240, label, 12.5, "c")]
    out.append(text(597, 272, note, 12, "m c"))
    out += [panel(x, 474, w, 104, 10) for x, w in ((32, 268), (314, 190), (518, 246), (778, 190))]
    out += [text(x, 498, label, 13, "m") for x, label in (
        (48, "Hottest chip"), (330, "Computing power"), (534, "Cooling power"),
        (794, "Cooling share"))]
    x_lim = BAR_X + _bar_px(T_j_lim_C)
    return out + [
        f'<rect x="{BAR_X}" y="546" width="{BAR_W}" height="8" rx="4" fill="{TRACK}"/>'
        f'<path d="M{x_lim:.1f} 540V560" stroke="{INK}" stroke-width="2"/>',
        text(x_lim, 573, f"{T_j_lim_C} °C limit", 11, "m c")]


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
    spin = f' class="rot" style="animation-duration:{turn_s:.2f}s"' if s_fan > 0 else ""
    out = []
    for k in range(3):
        cx = 823 + k * 56
        out += [f'<path class="up" style="animation-duration:{rise_s:.2f}s;'
                f'animation-delay:-{j * .4 + k * .23:.2f}s" d="M{cx - 14 + j * 14} 262v-16" '
                f'stroke="{air}" stroke-width="3" stroke-linecap="round" opacity=".7"/>'
                for j in range(3) if s_fan > 0]
        blades = "".join(f'<ellipse cx="{cx}" cy="281.5" rx="4.8" ry="9" fill="{FAN_BLADE}" '
                         f'transform="rotate({q} {cx} 292)"/>' for q in (0, 120, 240))
        out.append(f'<circle cx="{cx}" cy="292" r="22" fill="{PANEL}" stroke="{EDGE}" '
                   f'stroke-width="1.5"/><g{spin}>'
                   f'<circle cx="{cx}" cy="292" r="19" fill="none"/>{blades}</g>'
                   f'<circle cx="{cx}" cy="292" r="3" fill="{INK}"/>')
    return out + [text(879, 413, f"fans {100 * s_fan:.0f} %", 12.5, "b c")]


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
            text(728, 399, "ON" if on else "OFF", 14, "b c", INK if on else MUTED)]


def _flow(r: pd.Series) -> list[str]:
    """Moving coolant, pumps, chiller and loop temperatures; speeds follow the solved flows."""
    period_1_s, period_2_s = 1.1 * 140 / r.V_tcs_lpm, 1.1 * 100 / r.V_fws_lpm
    out = [f'<path class="fl" style="animation-duration:{period:.2f}s" d="{d}" stroke="{color}"/>'
           for loop, period in ((LOOP_1, period_1_s), (LOOP_2, period_2_s)) for d, color in loop]
    out += [_pump(PUMP_1, r.s_tcs), _pump(PUMP_2, r.V_fws_frac), *_chiller(r.W_chiller_W > 0)]
    return out + [text(238, 326, f"{r.T_tcs_ret:.0f} °C", 15, "b c", HOT),
                  text(238, 382, f"{r.T_tcs_sup:.0f} °C", 15, "b c", COOL),
                  text(420, 326, f"{r.V_tcs_lpm:.0f} L/min", 13, "m c"),
                  text(728, 326, f"{r.T_fws_ret:.0f} °C", 15, "b c", HOT),
                  text(642, 382, f"{r.T_fws_set:.0f} °C", 15, "b c", COOL),
                  text(302, 274, f"{r.T_j_max:.0f} °C chip", 17, "b c", HOT)]


def _readouts(r: pd.Series, gauges: list[tuple]) -> list[str]:
    out = []
    for cx, _, column, lo, hi, scale, unit in gauges:
        share = max(.02, min(1, (r[column] - lo) / (hi - lo)))
        out += [_gauge(cx, share, BLUE),
                text(cx, 212, f"{scale * r[column]:.0f} {unit}", 17, "b c")]
    color = AMBER if r.P_cool_W > HIGH_COOLING_W else COOL
    pumps_kW = (r.W_pump_tcs_W + r.W_pump_fws_W) / 1e3
    return out + [
        text(48, 533, f"{r.T_j_max:.0f} °C", 27, "b"),
        f'<rect x="{BAR_X}" y="546" width="{max(0, min(BAR_W, _bar_px(r.T_j_max))):.1f}" '
        'height="8" rx="4" '
        'fill="url(#fx)"/>',
        text(330, 540, f"{r.P_IT_W / 1e3:.0f} kW", 29, "b"),
        text(330, 564, f"{100 * r.u:.0f} % GPU load", 12.5, "m"),
        text(534, 540, f"{r.P_cool_W / 1e3:.1f} kW", 29, "b", color),
        text(534, 564, f"chiller {r.W_chiller_W / 1e3:.1f} · fans {r.W_fan_W / 1e3:.1f} · "
                        f"pumps {pumps_kW:.1f}", 12.5, "m"),
        text(794, 540, f"{100 * r.P_cool_W / r.P_total_W:.1f} %", 29, "b", color),
        text(794, 564, "of all power used", 12.5, "m")]


def gauge_specs(water_max_C: float, bounds: dict) -> list[tuple]:
    """The three gauges: (centre x, label, quantity, low, high, shown factor, unit).

    Args:
        water_max_C: top of the water-temperature gauge [°C].
        bounds: ``sampling_bounds.json``; its ranges are the other gauges' scales [-].
    """
    return [(492, "Water temp", "T_fws_set", bounds["T_fws_set"]["min"], water_max_C, 1, "°C"),
            *((cx, label, name, bounds[name]["min"], bounds[name]["max"], 100, "%")
              for cx, label, name in ((597, "Chip pump", "s_tcs"),
                                      (702, "Water flow", "V_fws_frac")))]


def still_parts(cfg: dict, gauges: list[tuple], title: str, note: str) -> list[str]:
    """Everything that does not change with the hour.

    Args:
        cfg: ``reference_rack.json``.
        gauges: ``gauge_specs``.
        title, note: the words above and below the gauges.
    """
    return [*_rack(cfg["n_trays"], cfg["gpus_per_tray"]), *_cold_plate(cfg["gpu_tdp_W"]),
            *_loops(), *_panels(gauges, cfg["T_j_lim_C"], title, note)]


def hour_values(r: pd.Series, gauges: list[tuple], icon: str) -> list[str]:
    """Weather, fans, flows and readouts of one solved point.

    Args:
        r: ``T_amb``, ``u``, ``T_fws_set``, ``s_tcs``, ``V_fws_frac`` and ``solve_rack``'s
            temperatures [°C], flows [L/min], ``s_fan`` [-] and powers [W].
        gauges: ``gauge_specs``.
        icon: "Cold dawn", "Mild noon" or "Extreme heat".
    """
    return [_weather_icon(icon), text(968, 152, f"{r.T_amb:.1f} °C", 26, "b e"),
            text(968, 172, "outside air", 12.5, "m e"),
            *_fans(r.s_fan, r.T_amb), *_flow(r), *_readouts(r, gauges)]


def live_svg(out: dict, inputs: dict, cfg: dict, bounds: dict) -> str:
    """The cooling loop at one solved point, for the app (D43).

    Args:
        out: ``solve_rack`` output.
        inputs: the ``solve_rack`` inputs that gave it.
        cfg: ``reference_rack.json``.
        bounds: ``sampling_bounds.json``; the app's slider ranges are the gauges' scales.
    """
    r = pd.Series(inputs | out)
    gauges = gauge_specs(bounds["T_fws_set"]["max"], bounds)
    body = [text(32, 46, "Digital twin: from AI chip to outdoor air", 27, "b"),
            text(32, 70, "One rack at your conditions and settings, solved by the physics "
                         "model.", 14.5, "m"),
            *still_parts(cfg, gauges, "Your three settings", "chosen in the sidebar"),
            text(32, 612, "Model estimates for an illustrative rack, not measurements.", 12.5,
                 "m"),
            *hour_values(r, gauges, "Extreme heat" if r.T_amb > HOT_AIR_C else "Mild noon")]
    description = (f"Hottest chip {r.T_j_max:.0f} °C, cooling power {r.P_cool_W / 1e3:.1f} kW, "
                   f"chiller {'on' if r.W_chiller_W > 0 else 'off'}, outside air "
                   f"{r.T_amb:.1f} °C.")
    return document(TWIN_H, "Cooling loop of the modelled AI rack", description, MOTION_CSS, body)
