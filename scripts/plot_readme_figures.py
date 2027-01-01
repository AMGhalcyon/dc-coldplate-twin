"""The README's drawings, from the stored results (decisions.md D41, D44, D49).

    python scripts/plot_readme_figures.py          # draw the five SVG charts
    python scripts/plot_readme_figures.py --twin   # render digital_twin.webp (needs Chrome, 1 min)
    python scripts/plot_readme_figures.py --data   # first rewrite the two CSVs

digital_twin.webp: the 3D model of the app in three solved hours of policy C (Phoenix, inference,
W32); coolant and fan speeds and colours follow the solved values. digital_twin_still.webp is its
last hour, for readers who ask for less motion, cold_plate.webp the opened cold plate, and
app/static/loop.webp the model alone, for browsers without WebGL. energy_saving.svg: policy C's
saving over B W32 as better fixed setting + hourly control. models_tried.svg: the validation-row
T_j_max error of every surrogate model tried. cooling_power.svg: the electrical power of each
cooling part, solved from ``golden_rack_inputs``. city_temperature.svg: outdoor temperature by month
in the three cities. surrogate_tests.svg: the final surrogate's T_j_max error on the main test and
the three stress tests. The policy C dataset and the weather files are not in the repository, so
reports/readme_figure_data_v1.csv keeps the three hours and the W32 hour counts, and
reports/readme_weather_v1.csv the monthly temperatures.
"""

import argparse
import json
import math
import shutil
import subprocess
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

import pandas as pd
from PIL import Image

from dcct.annual.policy_c import SOLVER_FLAGS
from dcct.annual.weather import ANNUAL_CONFIG, load_weather
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.pump import design_heat_W
from dcct.physics.solve_rack import solve_rack
from dcct.viz.scene import scene_data

DATASET = REPO_ROOT / "data" / "generated" / "policy_c_v2.parquet"
DATA_CSV = REPO_ROOT / "reports" / "readme_figure_data_v1.csv"
SPLIT_CSV = REPO_ROOT / "reports" / "best_fixed_v1.csv"
MODEL_CSVS = tuple(REPO_ROOT / "reports" / f"surrogate_{name}_validation_v1.csv"
                   for name in ("gbm", "hybrid", "mlp", "checks_final"))
SURROGATE_CONFIG = REPO_ROOT / "config" / "surrogate_final.json"
SPLITS_CONFIG = REPO_ROOT / "config" / "surrogate.json"
TEST_CSV = REPO_ROOT / "reports" / "surrogate_test_final_v1.csv"
WEATHER_CSV = REPO_ROOT / "reports" / "readme_weather_v1.csv"
FIGURES = REPO_ROOT / "reports" / "figures"
STATIC = REPO_ROOT / "app" / "static"
PAGE = REPO_ROOT / "scripts" / "model3d" / "readme_figure.html"
CHROME = ("chrome", "google-chrome", "chromium",
          "C:/Program Files/Google/Chrome/Application/chrome.exe")
RENDER_LIMIT_S, FRAME_MS, PIXEL_RATIO = 240, 83, 1.5

CASE = {"site": "phoenix", "workload": "inference", "w_class": "W32"}
HOURS = {"Cold dawn": "2025-01-22 06:00", "Mild noon": "2025-02-19 12:00",
         "Extreme heat": "2025-07-09 16:00"}
COLUMNS = ["T_amb", "u", "T_fws_set", "s_tcs", "V_fws_frac", "T_j_max", "T_tcs_sup", "T_tcs_ret",
           "T_fws_ret", "V_tcs_lpm", "V_fws_lpm", "s_fan", "P_IT_W", "W_pump_tcs_W",
           "W_pump_fws_W", "W_fan_W", "W_chiller_W", "P_cool_W", "P_total_W"]
SITES = {"phoenix": ("Phoenix", "hot, dry"), "ashburn": ("Ashburn", "humid"),
         "dublin": ("Dublin", "cool")}

MODELS = {  # name in the CSVs -> label, in the order tried
    "gbm": "Boosted trees, known trends forced",
    "gbm_free": "Boosted trees, free",
    "ridge": "Polynomial fit (the reference)",
    "0d_monotone": "Simple physics + trees, trends forced",
    "0d_free": "Simple physics + trees, free",
    "ridge_free": "Polynomial fit + trees",
    "mlp_multi": "Neural network, all outputs at once",
    "mlp_t_j": "Neural network, chip temperature only",
    "ridge_mlp": "Polynomial fit + neural network",
    "final": "Final: 5 networks on a polynomial fit",
}
W, SAVING_H, MODELS_H = 1000, 560, 600
MODELS_X, MODELS_PX_PER_DECADE, MODELS_MIN_K = 412, 168, 0.001
# narrower than the others, so its text stays readable on a phone
COOLING_W, COOLING_H, COOLING_X, COOLING_BAR_PX = 640, 496, 24, 470
COOLING_PARTS = {"W_fan_W": "Outdoor fans", "W_pump_fws_W": "Building water pump",
                 "W_pump_tcs_W": "Rack coolant pump", "W_chiller_W": "Chiller"}
SAVING_X, SAVING_PX_PER_PCT = 262, 234
BG, LINE, INK, MUTED = "#0b1613", "#3a5146", "#efe8da", "#a9b7ad"
ICE, COPPER, VIOLET = "#a9d3dc", "#d08a55", "#b98fd6"
NARROW_W = COOLING_W  # the phone-readable width, shared by the two charts below
CITY_H, CITY_X, CITY_PX_PER_MONTH, CITY_Y0, CITY_PX_PER_K = 520, 84, 39.5, 462, 7.4
CITY_COLORS = {"phoenix": COPPER, "ashburn": VIOLET, "dublin": ICE}
TESTS_H, TESTS_X, TESTS_PX_PER_DECADE, TESTS_MIN_K = 530, 56, 130, 0.001
SAVING_CSS = f"""text{{font-family:Archivo,-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,\
Arial,sans-serif;fill:{INK}}}.m{{fill:{MUTED}}}.b{{font-weight:600}}.e{{text-anchor:end}}\
.c{{text-anchor:middle}}.g{{transform-box:fill-box;transform-origin:left center;\
animation:g .9s cubic-bezier(.16,1,.3,1) both}}@keyframes g{{from{{transform:scaleX(0)}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}"""


def twin_scenes(hours: pd.DataFrame, cfg: dict) -> dict:
    """What readme_figure.html draws: the numbers of ``readme_figure_data_v1.csv`` as text, and
    the same three hours solved again for the 3D model.

    Args:
        hours: one row per scene, units as in the policy C dataset (°C, L/min, W).
        cfg: ``reference_rack.json``.
    """
    scenes = []
    for r in hours.itertuples():
        inputs = {key: getattr(r, key) for key in
                  ("T_amb", "u", "T_fws_set", "s_tcs", "V_fws_frac")} | {
            "RH_room": 0.5,  # only C2 depends on it, which the figure does not show
            "R_tim_Kcm2W": cfg["plate"]["R_tim_Kcm2W"], "phi_UA": cfg["cdu"]["phi_UA"],
            "gpus_in_series": 1}
        scenes.append({
            "name": r.scene, "scene": scene_data(solve_rack(inputs, cfg), inputs, cfg),
            "text": {
                "IT": f"{r.P_IT_W / 1e3:.0f} kW", "chiller": "ON" if r.W_chiller_W > 0 else "OFF",
                "amb": f"{r.T_amb:.1f} °C", "water_hot": f"{r.T_fws_ret:.0f} °C",
                "water_cold": f"{r.T_fws_set:.0f} °C", "chip": f"{r.T_j_max:.0f} °C",
                "cooling": f"{r.P_cool_W / 1e3:.1f} kW"}})
    return {"scenes": scenes}


def render_twin(scenes: dict) -> None:
    """Draw every frame in headless Chrome and write the four WebP files."""
    chrome = next((path for name in CHROME if (path := shutil.which(name))), None)
    if chrome is None:
        raise SystemExit("--twin needs Google Chrome")
    frames, stills, done = {}, {}, threading.Event()

    class Page(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

        def translate_path(self, path: str) -> str:
            return str(STATIC / Path(path).name if path.startswith("/static/") else PAGE)

        def do_GET(self) -> None:
            if self.path != "/hours.json":
                return super().do_GET()
            body = json.dumps(scenes).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path in ("/model", "/plate"):
                stills[self.path] = body
            elif self.path != "/done":
                frames[self.path] = body
            self.send_response(204)
            self.end_headers()
            if self.path == "/done":
                done.set()

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        browser = subprocess.Popen(
            [chrome, "--headless=new", f"--user-data-dir={profile}", "--window-size=1100,800",
             "--enable-logging=stderr",
             f"--force-device-scale-factor={PIXEL_RATIO}", "--ignore-gpu-blocklist",
             f"http://127.0.0.1:{server.server_port}/"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
        said = []
        threading.Thread(target=lambda: said.extend(
            line for line in browser.stderr if "CONSOLE" in line), daemon=True).start()
        try:
            if not done.wait(RENDER_LIMIT_S):
                raise SystemExit(f"{len(frames)} frames in {RENDER_LIMIT_S} s; page: {said}")
        finally:
            browser.terminate()
            browser.wait()
            server.shutdown()
    images = [Image.open(BytesIO(frames[name])).convert("RGB") for name in sorted(frames)]
    images[0].save(FIGURES / "digital_twin.webp", save_all=True, append_images=images[1:],
                   duration=FRAME_MS, loop=0, quality=66, method=4)
    per_scene = len(images) // len(scenes["scenes"])
    images[per_scene * len(scenes["scenes"]) - 6].save(FIGURES / "digital_twin_still.webp",
                                                      quality=88, method=6)
    for name, path, quality in (("/plate", FIGURES / "cold_plate.webp", 88),
                                ("/model", STATIC / "loop.webp", 84)):
        Image.open(BytesIO(stills[name])).convert("RGB").save(path, quality=quality, method=6)
    print(f"{len(images)} frames, {(FIGURES / 'digital_twin.webp').stat().st_size / 1e6:.1f} MB")


def text(x: float | str, y: float, content: str, size: float, cls: str = "",
         fill: str | None = None) -> str:
    color = f' style="fill:{fill}"' if fill else ""
    return f'<text x="{x}" y="{y}" font-size="{size}" class="{cls}"{color}>{content}</text>'


def _saving_bar(r: pd.Series, y: float, start_s: float, named: bool) -> list[str]:
    """One case: better fixed setting, then hourly control; ``named`` writes the parts' names."""
    x, fixed, hourly = (SAVING_X, r.from_fixed_pct * SAVING_PX_PER_PCT,
                        r.from_hourly_pct * SAVING_PX_PER_PCT)
    names = "" if not named else (
        text(f"{x + fixed / 2:.1f}", y + 22, "better fixed setting", 14.5, "b c", BG)
        + text(f"{x + fixed + hourly / 2:.1f}", y + 22, "hourly control", 14.5, "b c", BG))
    return [text(x - 14, y + 22, f"AI {r.workload}", 14.5, "e"),
            f'<rect class="g" style="animation-delay:{start_s:.2f}s" x="{x}" y="{y}" '
            f'width="{fixed - 1.5:.1f}" height="33" fill="{ICE}"/>'
            f'<rect class="g" style="animation-delay:{start_s + .6:.2f}s" '
            f'x="{x + fixed + 1.5:.1f}" y="{y}" width="{hourly - 1.5:.1f}" height="33" '
            f'fill="{COPPER}"/>',
            text(f"{x + fixed + hourly + 12:.1f}", y + 24, f"{r.saving_pct:.1f} %", 21, "b")
            + names]


def _summary(pct: pd.Series, MWh: pd.Series, n_hours: int, n_over: int) -> list[str]:
    parts = ((f"{pct.min():.1f}–{pct.max():.1f} %", "less total energy"),
             (f"{MWh.min():.0f}–{MWh.max():.0f} MWh", "saved per rack, per year"),
             (f"{n_over} hours", f"over a limit, of {n_hours:,} modelled"))
    return [f'<path d="M32 94H968M32 164H968" stroke="{LINE}"/>',
            *(text(x, 126, number, 24, "b") + text(x, 149, label, 14.5, "m")
              for x, (number, label) in zip((32, 262, 560), parts, strict=True))]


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
            *_summary(pct, d["saving_MWh"], counts.W32_hours, counts.W32_hours_over_a_limit)]
    y, start_s = 192, .2
    for i, (site, (name, climate)) in enumerate(SITES.items()):
        body += [text(32, y + 38, name, 21, "b"), text(32, y + 59, climate, 14, "m")]
        for j, workload in enumerate(("inference", "training")):
            body += _saving_bar(d.loc[(site, workload)], y, start_s, named=i == j == 0)
            y, start_s = y + 41, start_s + .18
        y += 26
    body.append(text(32, SAVING_H - 20, f"One {rack_kW:.0f} kW rack, {year} weather, "
                      f"{CASE['w_class']} water class. Model estimates, not measurements.", 12.5,
                      "m"))
    about = (f"Modelled yearly saving of {pct.min():.1f} to {pct.max():.1f} % against a fixed "
             f"{T_B_C:.0f} degree water setting, in Phoenix, Ashburn and Dublin.")
    return _svg(W, SAVING_H, title, about, body)


def _svg(width: int, height: int, title: str, about: str, body: list[str]) -> str:
    """The dark frame around a chart's ``body``, with its title and description."""
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" role="img" aria-labelledby="t d"><title id="t">{title}</title>'
        f'<desc id="d">{about}</desc>', f"<style>{SAVING_CSS}</style>",
        f'<rect width="{width}" height="{height}" fill="{BG}"/>', *body, "</svg>", ""])


def _models_x(error_K: float) -> float:
    """Position of an error [K] on the log axis."""
    return MODELS_X + math.log10(error_K / MODELS_MIN_K) * MODELS_PX_PER_DECADE


def models_svg(errors_K: pd.Series, target_K: float) -> str:
    """Mean absolute T_j_max error of each model in ``MODELS``, dots on a log axis.

    Args:
        errors_K: error against the solver on validation rows [K], indexed by the CSV model name.
        target_K: acceptance target for the same error [K].
    """
    title = "How the chip-temperature error fell, from first model to final"
    top, bottom = 118, 118 + 39 * len(MODELS)
    body = [text(32, 46, title, 27, "b"),
            text(32, 72, "Mean error against the physics solver, on validation rows. Lower is "
                         "better; each grid line is ten times the one before.", 15, "m")]
    for tick_K in (0.001, 0.01, 0.1, 1.0):
        x = _models_x(tick_K)
        body += [f'<path d="M{x:.1f} {top}V{bottom}" stroke="{LINE}"/>',
                 text(f"{x:.1f}", bottom + 24, f"{tick_K:g} K", 15, "m c")]
    x_target = _models_x(target_K)
    body += [f'<path d="M{x_target:.1f} {top}V{bottom}" stroke="{INK}" stroke-width="2" '
             'stroke-dasharray="6 5"/>',
             text(f"{x_target:.1f}", top - 10, f"target {target_K:g} K", 15, "b c")]
    for i, (model, label) in enumerate(MODELS.items()):
        value, y = errors_K[model], top + 27 + 39 * i
        x, bold = _models_x(value), "b " if model == "final" else ""
        body += [text(MODELS_X - 18, y + 6, label, 17, f"{bold}e"),
                 f'<circle cx="{x:.1f}" cy="{y}" r="8" '
                 f'fill="{ICE if value <= target_K else COPPER}"/>',
                 # the outline keeps the target line from running through a value
                 f'<g stroke="{BG}" stroke-width="6" paint-order="stroke">'
                 + text(f"{x + 15:.1f}", y + 6, f"{value:#.2g} K", 17, "b") + "</g>"]
    body += [text(32, MODELS_H - 44, "Validation rows also chose tree counts and when to stop "
                  "training, so errors are slightly optimistic.", 13, "m"),
             text(32, MODELS_H - 22, "Surrogate against the solver only, not against real "
                  "hardware.", 13, "m")]
    about = (f"Mean chip temperature error on validation rows fell from "
             f"{errors_K[next(iter(MODELS))]:#.2g} K for the first model to "
             f"{errors_K['final']:#.2g} K for the final one; the target is {target_K:g} K.")
    return _svg(W, MODELS_H, title, about, body)


def models_drawing() -> str:
    """models_tried.svg from the committed tables."""
    d = pd.concat([pd.read_csv(path) for path in MODEL_CSVS])
    # the checks file has no split column: it scores the random split's validation rows
    split = d["split"].fillna("random")
    d = d[(split == "random") & (d["quantity"] == "T_j_max") & (d["metric"] == "MAE")]
    errors_K = d.set_index("model")["value"].astype(float)
    if not errors_K.index.is_unique:
        raise ValueError(f"two errors for one model: {sorted(errors_K.index)}")
    return models_svg(errors_K, load_config(SURROGATE_CONFIG)["targets"]["T_j_MAE_K"]["max"])


def cooling_svg(out: dict, inputs: dict, rack_kW: float) -> str:
    """Electrical power of each cooling part, largest first; together they are P_cool_W.

    Args:
        out: ``solve_rack`` output [W].
        inputs: the solved case (u [-], T_amb and T_fws_set [°C]).
        rack_kW: design heat [kW].
    """
    parts = sorted(COOLING_PARTS, key=lambda key: out[key], reverse=True)
    title = (f"Moving {rack_kW:.0f} kW of heat outdoors takes",
             f"{out['P_cool_W'] / 1e3:.1f} kW of electricity, mostly for fans")
    body = [text(COOLING_X, 44, title[0], 28, "b"), text(COOLING_X, 78, title[1], 28, "b"),
            text(COOLING_X, 118, f"Design case: full load, {inputs['T_amb']:.0f} °C outside, "
                                 f"{inputs['T_fws_set']:.0f} °C water.", 21, "m"),
            text(COOLING_X, 146, "Model estimate.", 21, "m")]
    for i, key in enumerate(parts):
        y, width = 176 + 76 * i, out[key] / out[parts[0]] * COOLING_BAR_PX
        body += [text(COOLING_X, y + 20, COOLING_PARTS[key], 24),
                 f'<rect class="g" style="animation-delay:{.2 + .18 * i:.2f}s" x="{COOLING_X}" '
                 f'y="{y + 30}" width="{width:.2f}" height="30" '
                 f'fill="{COPPER if i == 0 else ICE}"/>',
                 text(f"{COOLING_X + width + 12:.1f}", y + 54, f"{out[key]:.0f} W", 24, "b")]
    about = ", ".join(f"{COOLING_PARTS[key].lower()} {out[key]:.0f} W" for key in parts)
    return _svg(COOLING_W, COOLING_H, " ".join(title), f"Design case: {about}.", body)


def cooling_drawing() -> str:
    """cooling_power.svg from a fresh solve of the design case."""
    cfg = load_config()
    inputs = cfg["golden_rack_inputs"]
    return cooling_svg(solve_rack(inputs, cfg), inputs, design_heat_W(cfg) / 1000)


def city_svg(monthly: pd.DataFrame, year: int) -> str:
    """Outdoor temperature by month, one line per city, its warmest month marked.

    Args:
        monthly: ``readme_weather_v1.csv``: site, month [1-12], T_amb_median_C [°C].
        year: weather year.
    """
    title = ("Phoenix is hot for months,", "Dublin stays mild all year")
    right = CITY_X + 11 * CITY_PX_PER_MONTH
    body = [text(24, 44, title[0], 28, "b"), text(24, 78, title[1], 28, "b"),
            text(24, 118, f"Outdoor air by month, {year} (monthly median)", 21, "m")]
    for T_C in (0, 10, 20, 30, 40):
        y = CITY_Y0 - T_C * CITY_PX_PER_K
        body += [f'<path d="M{CITY_X} {y:.1f}H{right:.1f}" stroke="{LINE}"/>',
                 text(CITY_X - 10, f"{y + 7:.1f}", f"{T_C} °C", 20, "m e")]
    for month, name in ((1, "Jan"), (4, "Apr"), (7, "Jul"), (10, "Oct")):
        body.append(text(f"{CITY_X + (month - 1) * CITY_PX_PER_MONTH:.1f}", CITY_Y0 + 38, name, 20,
                         "m c"))
    peaks = []
    for site, color in CITY_COLORS.items():
        T_C = monthly[monthly["site"] == site].set_index("month")["T_amb_median_C"].sort_index()
        points = [(CITY_X + (m - 1) * CITY_PX_PER_MONTH, CITY_Y0 - T * CITY_PX_PER_K)
                  for m, T in T_C.items()]
        x, y = points[T_C.argmax()]
        name = SITES[site][0]
        peaks.append(f"{name} {T_C.max():.1f} °C")
        body += [f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in points)}" '
                 f'fill="none" stroke="{color}" stroke-width="3.5" stroke-linejoin="round" '
                 'stroke-linecap="round"/>',
                 f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="{color}"/>',
                 # the outline keeps the grid lines from running through the value
                 f'<g stroke="{BG}" stroke-width="7" paint-order="stroke">'
                 + text(f"{x:.1f}", f"{y - 15:.1f}", f"{T_C.max():.1f} °C", 22, "b c") + "</g>",
                 text(f"{right + 12:.1f}", f"{points[-1][1] + 7:.1f}", name, 22, "b")]
    return _svg(NARROW_W, CITY_H, " ".join(title),
                f"Warmest month by monthly median: {', '.join(peaks)}.", body)


def city_drawing() -> str:
    """city_temperature.svg from the committed monthly table."""
    return city_svg(pd.read_csv(WEATHER_CSV), load_config(ANNUAL_CONFIG)["year"])


def weather_data() -> pd.DataFrame:
    """Median outdoor temperature [°C] per site and month of the local weather files."""
    cfg, rack_cfg = load_config(ANNUAL_CONFIG), load_config()
    rows = []
    for site in SITES:
        d = load_weather(site, cfg, rack_cfg)
        median_C = d.groupby(d["time_local"].dt.month)["T_amb"].median().round(2)
        rows += [{"site": site, "month": m, "T_amb_median_C": T} for m, T in median_C.items()]
    return pd.DataFrame(rows)


def tests_svg(errors_K: pd.Series, labels: dict[str, str]) -> str:
    """Mean absolute T_j_max error on each test, dots on a log axis; the largest in copper.

    Args:
        errors_K: error against the solver on test rows [K], indexed by split.
        labels: split -> the words shown for it, in drawing order.
    """
    title = ("Accurate in three of four tests,", "not on a layout it never saw")
    top, bottom = 172, 172 + 76 * len(labels)
    body = [text(24, 44, title[0], 28, "b"), text(24, 78, title[1], 28, "b"),
            text(24, 116, "Mean chip temperature error against the physics", 21, "m"),
            text(24, 143, "solver. Each grid line is ten times the one before.", 21, "m")]
    for tick_K in (0.001, 0.01, 0.1, 1, 10):
        x = TESTS_X + math.log10(tick_K / TESTS_MIN_K) * TESTS_PX_PER_DECADE
        body += [f'<path d="M{x:.1f} {top}V{bottom}" stroke="{LINE}"/>',
                 text(f"{x:.1f}", bottom + 30, f"{tick_K:g} K", 20, "m c")]
    for i, (split, label) in enumerate(labels.items()):
        y, value = top + 26 + 76 * i, errors_K[split]
        x = TESTS_X + math.log10(value / TESTS_MIN_K) * TESTS_PX_PER_DECADE
        body += [f'<circle cx="{x:.1f}" cy="{y + 24}" r="9" '
                 f'fill="{COPPER if value == errors_K.max() else ICE}"/>',
                 # the outline keeps the grid lines from running through the words
                 f'<g stroke="{BG}" stroke-width="7" paint-order="stroke">'
                 + text(TESTS_X + 8, y, label, 22)
                 + text(f"{x + 18:.1f}", y + 32, f"{value:#.2g} K", 24, "b") + "</g>"]
    about = "; ".join(f"{label} {errors_K[split]:#.2g} K" for split, label in labels.items())
    return _svg(NARROW_W, TESTS_H, " ".join(title), f"Mean error: {about}.", body)


def tests_drawing() -> str:
    """surrogate_tests.svg from the committed test scores."""
    d, splits = pd.read_csv(TEST_CSV), load_config(SPLITS_CONFIG)["splits"]
    errors_K = d[(d["quantity"] == "T_j_max") & (d["metric"] == "MAE")].set_index("split")["value"]
    return tests_svg(errors_K.astype(float), {
        "random": "Main test",
        "extrap_T_amb": f"Stress: {splits['extrap_T_amb']['test_from']:.0f} °C outside or hotter",
        "extrap_u": f"Stress: load above {splits['extrap_u']['test_from']:.0%}".replace("%", " %"),
        "topology": "Stress: two chips in a row"})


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


def saving_drawing() -> str:
    """energy_saving.svg from the committed tables."""
    cfg, annual = load_config(), load_config(ANNUAL_CONFIG)
    T_B_C = (cfg["constraints"]["w_class_limits_C"][CASE["w_class"]]
             + annual["policies"]["B_offset_K"])
    return saving_svg(pd.read_csv(SPLIT_CSV), pd.read_csv(DATA_CSV), design_heat_W(cfg) / 1000,
                      T_B_C, annual["year"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", action="store_true",
                        help=f"rewrite {DATA_CSV.name} and {WEATHER_CSV.name} first")
    parser.add_argument("--twin", action="store_true", help="render the WebP pictures in Chrome")
    args = parser.parse_args()
    if args.data:
        figure_data(pd.read_parquet(DATASET)).to_csv(DATA_CSV, index=False, lineterminator="\n")
        weather_data().to_csv(WEATHER_CSV, index=False, lineterminator="\n")
        print(DATA_CSV, WEATHER_CSV)
    FIGURES.mkdir(parents=True, exist_ok=True)
    for name, draw in (("energy_saving", saving_drawing), ("models_tried", models_drawing),
                       ("cooling_power", cooling_drawing), ("city_temperature", city_drawing),
                       ("surrogate_tests", tests_drawing)):
        (FIGURES / f"{name}.svg").write_text(draw(), encoding="utf-8", newline="\n")
    if args.twin:
        render_twin(twin_scenes(pd.read_csv(DATA_CSV), load_config()))


if __name__ == "__main__":
    main()
