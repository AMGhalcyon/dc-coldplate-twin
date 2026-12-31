"""The README's two drawings, from the stored results (decisions.md D41, D44).

    python scripts/plot_readme_figures.py          # draw energy_saving.svg from the committed CSVs
    python scripts/plot_readme_figures.py --twin   # render digital_twin.webp (needs Chrome, 1 min)
    python scripts/plot_readme_figures.py --data   # first rewrite the CSV from the policy C dataset

digital_twin.webp: the 3D model of the app in three solved hours of policy C (Phoenix, inference,
W32); coolant and fan speeds and colours follow the solved values. digital_twin_still.webp is its
last hour, for readers who ask for less motion, and app/static/loop.webp the model alone, for
browsers without WebGL. energy_saving.svg: policy C's saving over B W32 as better fixed setting +
hourly control. The policy C dataset is not in the repository, so reports/readme_figure_data_v1.csv
keeps the three hours and the W32 hour counts.
"""

import argparse
import json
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
from dcct.annual.weather import ANNUAL_CONFIG
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.pump import design_heat_W
from dcct.physics.solve_rack import solve_rack
from dcct.viz.scene import scene_data

DATASET = REPO_ROOT / "data" / "generated" / "policy_c_v2.parquet"
DATA_CSV = REPO_ROOT / "reports" / "readme_figure_data_v1.csv"
SPLIT_CSV = REPO_ROOT / "reports" / "best_fixed_v1.csv"
BOUNDS_CONFIG = REPO_ROOT / "config" / "sampling_bounds.json"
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

W, SAVING_H = 1000, 560
SAVING_X, SAVING_PX_PER_PCT = 262, 234
BG, LINE, INK, MUTED = "#0b1613", "#3a5146", "#efe8da", "#a9b7ad"
ICE, COPPER = "#a9d3dc", "#d08a55"
SAVING_CSS = f"""text{{font-family:Archivo,-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,\
Arial,sans-serif;fill:{INK}}}.m{{fill:{MUTED}}}.b{{font-weight:600}}.e{{text-anchor:end}}\
.c{{text-anchor:middle}}.g{{transform-box:fill-box;transform-origin:left center;\
animation:g .9s cubic-bezier(.16,1,.3,1) both}}@keyframes g{{from{{transform:scaleX(0)}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}"""


def twin_scenes(hours: pd.DataFrame, cfg: dict, bounds: dict, year: int) -> dict:
    """What readme_figure.html draws: the numbers of ``readme_figure_data_v1.csv`` as text, and
    the same three hours solved again for the 3D model.

    Args:
        hours: one row per scene, units as in the policy C dataset (°C, L/min, W).
        cfg: ``reference_rack.json``.
        bounds: ``sampling_bounds.json``, the optimizer's box; its ranges are the dials' scales.
        year: weather year.
    """
    scenes = []
    for r in hours.itertuples():
        when = pd.Timestamp(r.time_local)
        inputs = {key: getattr(r, key) for key in
                  ("T_amb", "u", "T_fws_set", "s_tcs", "V_fws_frac")} | {
            "RH_room": 0.5,  # only C2 depends on it, which the figure does not show
            "R_tim_Kcm2W": cfg["plate"]["R_tim_Kcm2W"], "phi_UA": cfg["cdu"]["phi_UA"],
            "gpus_in_series": 1}
        top_C = cfg["constraints"]["w_class_limits_C"][CASE["w_class"]]
        dials = [("Water temp", f"{r.T_fws_set:.0f} °C", r.T_fws_set, "T_fws_set", top_C),
                 ("Chip pump", f"{100 * r.s_tcs:.0f} %", r.s_tcs, "s_tcs", None),
                 ("Water flow", f"{100 * r.V_fws_frac:.0f} %", r.V_fws_frac, "V_fws_frac", None)]
        scenes.append({
            "name": r.scene, "scene": scene_data(solve_rack(inputs, cfg), inputs, cfg),
            "dials": [(name, shown, (value - bounds[key]["min"])
                       / ((top or bounds[key]["max"]) - bounds[key]["min"]))
                      for name, shown, value, key, top in dials],
            "text": {
                "when": f"{when.day} {when:%B}, {when:%H:%M}", "amb": f"{r.T_amb:.1f} °C",
                "IT": f"{r.P_IT_W / 1e3:.0f} kW", "load": f"{100 * r.u:.0f} % GPU load",
                "chiller": "ON" if r.W_chiller_W > 0 else "OFF",
                "fans": f"fans {100 * r.s_fan:.0f} %",
                "coolant": f"{r.T_tcs_ret:.0f} → {r.T_tcs_sup:.0f} °C",
                "coolant_flow": f"{r.V_tcs_lpm:.0f} L/min",
                "water_hot": f"{r.T_fws_ret:.0f} °C", "water_cold": f"{r.T_fws_set:.0f} °C",
                "water_flow": f"{r.V_fws_lpm:.0f} L/min", "chip": f"{r.T_j_max:.0f} °C",
                "cooling": f"{r.P_cool_W / 1e3:.1f} kW",
                "chiller_part": f"chiller {r.W_chiller_W / 1e3:.1f}",
                "fan_part": f"fans {r.W_fan_W / 1e3:.1f}",
                "pump_part": f"pumps {(r.W_pump_tcs_W + r.W_pump_fws_W) / 1e3:.1f}",
                "share": f"{100 * r.P_cool_W / r.P_total_W:.1f} % of all power used"}})
    return {"scenes": scenes, "most_W": float(hours["P_cool_W"].max()),
            "note": f"Three real hours of {year} weather in Phoenix (AI inference, "
                    f"{CASE['w_class']}), from the full-year run. Model estimates, not "
                    "measurements. The layout is illustrative."}


def render_twin(scenes: dict) -> None:
    """Draw every frame in headless Chrome and write the three WebP files."""
    chrome = next((path for name in CHROME if (path := shutil.which(name))), None)
    if chrome is None:
        raise SystemExit("--twin needs Google Chrome")
    frames, model, done = {}, [], threading.Event()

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
            if self.path == "/model":
                model.append(body)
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
    Image.open(BytesIO(model[0])).convert("RGB").save(STATIC / "loop.webp", quality=84, method=6)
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
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {SAVING_H}" width="{W}" '
        f'height="{SAVING_H}" role="img" aria-labelledby="t d"><title id="t">{title}</title>'
        f'<desc id="d">{about}</desc>', f"<style>{SAVING_CSS}</style>",
        f'<rect width="{W}" height="{SAVING_H}" fill="{BG}"/>', *body, "</svg>", ""])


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
                        help=f"rewrite {DATA_CSV.name} from {DATASET.name} first")
    parser.add_argument("--twin", action="store_true", help="render digital_twin.webp in Chrome")
    args = parser.parse_args()
    if args.data:
        figure_data(pd.read_parquet(DATASET)).to_csv(DATA_CSV, index=False, lineterminator="\n")
        print(DATA_CSV)
    FIGURES.mkdir(parents=True, exist_ok=True)
    (FIGURES / "energy_saving.svg").write_text(saving_drawing(), encoding="utf-8", newline="\n")
    if args.twin:
        render_twin(twin_scenes(pd.read_csv(DATA_CSV), load_config(), load_config(BOUNDS_CONFIG),
                                load_config(ANNUAL_CONFIG)["year"]))


if __name__ == "__main__":
    main()
