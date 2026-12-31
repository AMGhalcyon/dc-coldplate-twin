"""The Streamlit app: its numbers, messages, pages and files (SPEC §13; decisions.md D43, D44)."""

import importlib.util
import json
import re
import tomllib

import pandas as pd
import pytest

from dcct.physics import solve_rack as solver
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.constraints import dew_point
from dcct.physics.leakage import ThermalRunawayError
from dcct.physics.props import PropertyRangeError
from dcct.viz.scene import scene_data

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
pytest.importorskip("torch")

import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = REPO_ROOT / "app" / "streamlit_app.py"
TIMEOUT_S = 90
CFG = load_config()
# the app's starting point: 90 % load, mild weather, policy B's flows and water
START = {"u": 0.9, "T_amb": 20.0, "RH_room": 0.5, "T_fws_set": 30.0, "s_tcs": 0.76,
         "V_fws_frac": 1.0, "R_tim_Kcm2W": 0.03, "phi_UA": 1.0, "gpus_in_series": 1}


@pytest.fixture(autouse=True)
def fresh_cache():
    st.cache_data.clear()


@pytest.fixture(scope="module")
def app_module():
    spec = importlib.util.spec_from_file_location("streamlit_app_under_test", APP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_app(**sliders) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=TIMEOUT_S).run()
    for key, value in sliders.items():
        at.slider(key=key).set_value(value)
    at = at.run() if sliders else at
    assert not at.exception, [e.message for e in at.exception]
    return at


def solved(**changes) -> dict:
    return solver.solve_rack(START | changes, CFG)


def metric(at: AppTest, label: str) -> str:
    return next(m.value for m in at.metric if m.label == label)


def optimized(at: AppTest) -> dict[str, float]:
    """The optimized values under the headline numbers."""
    return {m.label: float(m.delta.split()[0]) for m in at.metric if "optimized" in (m.delta or "")}


def shown(at: AppTest) -> str:
    """Every sentence on the page, in one string."""
    kinds = (at.markdown, at.caption, at.warning, at.error, at.success, at.info)
    return "\n".join(str(e.value) for kind in kinds for e in kind)


def test_the_app_starts_with_the_solver_s_numbers():
    at = run_app()
    out = solved()
    assert metric(at, "Hottest chip") == f"{out['T_j_max']:.1f} °C"
    assert metric(at, "IT power") == f"{out['P_IT_W'] / 1e3:.2f} kW"
    assert metric(at, "Cooling power") == f"{out['P_cool_W'] / 1e3:.2f} kW"
    assert metric(at, "Total power") == f"{out['P_total_W'] / 1e3:.2f} kW"
    assert "not measurements" in shown(at)


def test_two_gpus_in_series_solve_like_the_solver():
    at = run_app()
    at.radio(key="gpus_in_series").set_value(2).run()
    assert metric(at, "Hottest chip") == f"{solved(gpus_in_series=2)['T_j_max']:.1f} °C"
    assert metric(at, "Total power") == f"{solved(gpus_in_series=2)['P_total_W'] / 1e3:.2f} kW"


def test_optimize_shows_a_verified_setting_with_its_caveat_until_an_input_changes():
    at = run_app()
    at.button(key="optimize").click().run()
    assert not at.exception
    assert "at the default model parameters only" in shown(at)
    assert optimized(at)["Total power"] < float(metric(at, "Total power").split()[0])
    at.slider(key="u").set_value(0.8).run()
    assert "at the default model parameters only" not in shown(at)
    assert not optimized(at)


def test_no_allowed_setting_is_not_called_optimized():
    at = run_app(u=0.1, T_amb=-10.0, RH_room=0.7)
    at.selectbox(key="w_class").set_value("W17").run()
    at.button(key="optimize").click().run()
    assert not at.exception
    text = shown(at)
    assert "No allowed setting found" in text and "C2" in text
    assert "default model parameters only" not in text and not at.success
    assert not optimized(at)


def test_a_range_that_passes_the_chip_limit_is_said_in_words():
    text = shown(run_app())
    assert "past the 90 °C limit" in text and "chip-to-lid resistance" in text
    assert "Inputs are moved one at a time. Several together can be worse." in text
    assert "±0.003 K" in text


def test_a_chip_already_past_the_limit_is_not_said_to_be_able_to_pass_it():
    text = shown(run_app(T_fws_set=45.0))
    assert "already past the 90 °C limit" in text and "can take the chip past" not in text
    assert "chip-to-lid resistance" in text
    # inputs that leave the chip where it is push it no higher
    assert "chiller efficiency" not in text and "outdoor fan power" not in text


def test_no_limit_sentence_when_every_range_stays_below_it():
    assert "past the 90 °C limit" not in shown(run_app(u=0.2, T_fws_set=15.0))


@pytest.mark.parametrize("error", [ThermalRunawayError("forced"), PropertyRangeError("forced")],
                         ids=["thermal runaway", "property range"])
def test_a_failed_extra_solve_says_no_steady_state(monkeypatch, error):
    real = solver.solve_rack

    def fails_at_high_resistance(inputs, cfg):
        if cfg["plate"]["R_jc_KW"] > 0.015:
            raise error
        return real(inputs, cfg)

    monkeypatch.setattr(solver, "solve_rack", fails_at_high_resistance)
    at = run_app()
    assert "no steady state" in shown(at) and "chip-to-lid resistance" in shown(at).lower()
    assert metric(at, "Hottest chip") and len(at.table) == 1


def test_humidity_decides_c2_by_the_dew_point():
    def c2(RH_room):
        table = run_app(u=0.2, T_fws_set=15.0, RH_room=RH_room).table[0].value
        return table.set_index("Limit").loc["C2 supply above dew point", "Status"]

    T_sup = solved(u=0.2, T_fws_set=15.0)["T_tcs_sup"]
    margin = CFG["constraints"]["dew_margin_K"]
    for RH_room, status in ((0.2, "met"), (0.7, "broken")):
        assert (T_sup >= dew_point(24.0, RH_room, CFG) + margin) == (status == "met")
        assert c2(RH_room).startswith(status)


def test_the_power_curve_is_the_solver_s_within_5_watts(app_module):
    curve = app_module.power_curve(tuple(sorted(START.items())), "W32").set_index("T_fws_set")
    for T in (15.0, 22.0, 30.0, 38.0, 45.0):
        assert curve.loc[T, "P_total_W"] == pytest.approx(solved(T_fws_set=T)["P_total_W"], abs=5)


def test_the_power_curve_calls_nothing_above_the_water_class_limit_allowed(app_module):
    inputs = START | {"u": 0.5, "T_amb": 10.0, "RH_room": 0.3}
    curve = app_module.power_curve(tuple(sorted(inputs.items())), "W17")
    above = curve["T_fws_set"] > CFG["constraints"]["w_class_limits_C"]["W17"]
    assert not curve.loc[above, "ok"].any() and curve.loc[~above, "ok"].any()


# --- the 3D view and the other pages -----------------------------------------------------------

def run_page(module: str) -> AppTest:
    at = AppTest.from_string(f"import {module}\n{module}.show()", default_timeout=TIMEOUT_S).run()
    assert not at.exception, [e.message for e in at.exception]
    return at


def test_the_3d_view_gets_the_solved_point(monkeypatch, app_module):
    import web3d
    given = []
    monkeypatch.setattr(web3d, "live_view", lambda data: given.append(data) or True)
    app_module.show_scene(solved(), START)
    assert given == [scene_data(solved(), START, CFG)]
    assert given[0]["T_j_max"] == solved()["T_j_max"] and given[0]["T_limit"] == 90


def test_the_3d_view_shows_the_optimized_setting_until_an_input_changes(monkeypatch, app_module):
    import web3d
    given = []
    monkeypatch.setattr(web3d, "live_view", lambda data: given.append(data) or True)
    at = run_app()
    at.button(key="optimize").click().run()
    assert not at.exception
    total_kW = (given[-1]["P_IT_W"] + given[-1]["P_cool_W"]) / 1e3
    assert total_kW == pytest.approx(optimized(at)["Total power"], abs=0.006)
    assert "3D model shows the optimized setting" in shown(at)
    at.slider(key="u").set_value(0.8).run()
    assert given[-1]["T_j_max"] == pytest.approx(solved(u=0.8)["T_j_max"])
    assert "3D model shows the optimized setting" not in shown(at)


def test_without_webgl_the_page_shows_a_picture_and_keeps_its_numbers(monkeypatch, app_module):
    import web3d
    shown_images = []
    monkeypatch.setattr(web3d, "live_view", lambda data: False)
    monkeypatch.setattr(app_module.st, "image", lambda path, **_: shown_images.append(path))
    app_module.show_scene(solved(), START)
    assert shown_images == [str(web3d.STATIC / "loop.webp")]


def test_the_story_starts_where_the_live_page_starts(app_module):
    import physics_page
    values = physics_page.values()
    assert values["scene"] == scene_data(solved(), START, CFG)
    assert "not measurements" in shown(run_page("physics_page"))


def test_the_annual_page_draws_the_stored_tables(app_module):
    import annual_page
    split = pd.read_csv(annual_page.SPLIT_CSV)
    fixed, hourly = annual_page.split_figure(split).data
    assert [*fixed.x] == [*split["from_fixed_pct"]] and [*hourly.x] == [*split["from_hourly_pct"]]
    at = run_page("annual_page")
    assert len(at.dataframe[0].value) == (~pd.read_csv(annual_page.ANNUAL_CSV)["repeat"]).sum()
    assert "not measurements" in shown(at)


def test_every_file_the_scripts_load_is_there():
    static = REPO_ROOT / "app" / "static"
    code = {path.name: path.read_text(encoding="utf-8") for path in static.glob("*.js")
            if not path.name.startswith("three-")}
    wanted = {name for text in code.values()
              for name in re.findall(r'(?:from "\./|url\(")([\w.-]+)"', text)}
    shaded = re.search(r"const SHADED = \[(.*?)\]", code["rack_model.js"]).group(1)
    wanted |= {f"ao_{name}.webp" for name in re.findall(r'"(\w+)"', shaded)}
    assert len(wanted) > 10 and not [name for name in wanted if not (static / name).is_file()]
    config = tomllib.loads((REPO_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["server"]["enableStaticServing"]
    for face in config["theme"]["fontFaces"]:
        assert (REPO_ROOT / face["url"]).is_file()
    # sizes that the scene and the CAD part take from the config must not drift
    assert f"TRAYS = {CFG['n_trays']}," in code["rack_model.js"]


# --- what the host installs -------------------------------------------------------------------

def test_the_app_requirements_pin_the_versions_that_wrote_the_model():
    lines = (REPO_ROOT / "app" / "requirements.txt").read_text(encoding="utf-8").splitlines()
    specs = [line.split(";")[0].strip() for line in lines if not line.startswith("#")]
    pins = dict(spec.split("==") for spec in specs if "==" in spec)  # without the markers
    saved = json.loads((REPO_ROOT / "models" / "surrogate_final_v1.json").read_text())["versions"]
    for package in ("numpy", "scipy", "pandas", "joblib", "scikit-learn", "torch"):
        assert pins[package] == saved[package], package
    for package in ("SALib", "pyarrow", "streamlit", "plotly"):
        assert re.fullmatch(r"\d+(\.\d+)+", pins[package]), package
    assert any("download.pytorch.org/whl/cpu" in line and 'sys_platform == "linux"' in line
               and f"torch-{saved['torch']}%2Bcpu-cp311" in line for line in lines)
