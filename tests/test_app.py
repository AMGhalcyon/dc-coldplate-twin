"""The Streamlit app and its live loop drawing (SPEC §13; decisions.md D43)."""

import importlib.util
import json
import re
import xml.etree.ElementTree as ET

import pytest

from dcct.physics import solve_rack as solver
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.constraints import dew_point
from dcct.physics.leakage import ThermalRunawayError
from dcct.physics.props import PropertyRangeError
from dcct.viz import twin

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
pytest.importorskip("torch")

import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = REPO_ROOT / "app" / "streamlit_app.py"
SVG = "{http://www.w3.org/2000/svg}"
TIMEOUT_S = 90
CFG = load_config()
BOUNDS = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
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
    assert any(m.label == "Optimized total power" for m in at.metric)
    at.slider(key="u").set_value(0.8).run()
    assert "at the default model parameters only" not in shown(at)
    assert not any(m.label == "Optimized total power" for m in at.metric)


def test_no_allowed_setting_is_not_called_optimized():
    at = run_app(u=0.1, T_amb=-10.0, RH_room=0.7)
    at.selectbox(key="w_class").set_value("W17").run()
    at.button(key="optimize").click().run()
    assert not at.exception
    text = shown(at)
    assert "No allowed setting found" in text and "C2" in text
    assert "default model parameters only" not in text and not at.success
    assert not any(m.label == "Optimized total power" for m in at.metric)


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


# --- the drawing ------------------------------------------------------------------------------

def drawing(inputs: dict | None = None, **changes) -> tuple[str, dict]:
    given = START | (inputs or {})
    out = solver.solve_rack(given, CFG) | changes
    return twin.live_svg(out, given, CFG, BOUNDS), given | out


def test_the_live_drawing_is_one_safe_scene_without_the_readme_s_hours():
    svg, r = drawing()
    root = ET.fromstring(svg)
    for node in root.iter():
        assert node.tag.removeprefix(SVG) not in ("script", "foreignObject", "image", "a", "use")
        assert not [k for k in node.attrib if k.lower().startswith("on") or "href" in k]
    assert set(re.findall(r"url\((.)", svg)) == {"#"}
    assert 'class="sc' not in svg
    for gone in ("Phoenix", "January", "February", "July", "Three real hours", "every hour"):
        assert gone not in svg
    texts = [t.text for t in root.iter(SVG + "text")]
    for expected in (f"{r['T_j_max']:.0f} °C", f"{r['T_tcs_sup']:.0f} °C",
                     f"{r['T_tcs_ret']:.0f} °C", f"{r['V_tcs_lpm']:.0f} L/min",
                     f"{r['P_IT_W'] / 1e3:.0f} kW", f"{r['P_cool_W'] / 1e3:.1f} kW",
                     f"{r['T_amb']:.1f} °C", f"fans {100 * r['s_fan']:.0f} %"):
        assert expected in texts, expected


def test_the_water_gauge_spans_the_app_s_whole_range():
    top = BOUNDS["T_fws_set"]["max"]
    assert twin.gauge_specs(top, BOUNDS)[0][3:5] == (15, 45)
    svg, _ = drawing(inputs={"T_fws_set": float(top)})
    full = re.search(r'<path d="(M454[^"]*)"', svg).group(1)
    assert svg.count(f'd="{full}"') == 2  # the track, and the value filling it


def test_a_chip_above_100_and_fans_off_stay_inside_the_drawing():
    hot, _ = drawing(T_j_max=120.0, s_fan=0.0)
    assert f'width="{twin.BAR_W:.1f}" height="8"' in hot and ">120 °C<" in hot
    assert ">fans 0 %<" in hot
    running, _ = drawing(s_fan=0.5)
    assert running.count('class="rot"') - hot.count('class="rot"') == 3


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
