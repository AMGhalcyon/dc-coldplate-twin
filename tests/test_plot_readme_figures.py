"""The README's drawings: every number they show against the CSVs and the configs."""

import importlib
import json
import re
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack

SVG = "{http://www.w3.org/2000/svg}"
REPORTS = REPO_ROOT / "reports"


@pytest.fixture(scope="module")
def plot():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("plot_readme_figures")


@pytest.fixture(scope="module")
def hours():
    return pd.read_csv(REPORTS / "readme_figure_data_v1.csv")


@pytest.fixture(scope="module")
def split():
    d = pd.read_csv(REPORTS / "best_fixed_v1.csv")
    return d[d["w_class"] == "W32"].set_index(["site", "workload"])


def config(name):
    return json.loads((REPO_ROOT / "config" / name).read_text(encoding="utf-8"))


def root_of(name):
    return ET.parse(REPORTS / "figures" / name).getroot()


def texts(node):
    return [t.text for tag in ("title", "desc", "text") for t in node.iter(SVG + tag)]


def numbers(strings):
    """Every number shown, as written; W32 is a name and not a number."""
    return re.findall(r"\d[\d,]*(?:\.\d+)?", " ".join(strings).replace("W32", ""))


def assert_shown(shown, expected):
    """Each number shown is the expected value, rounded to the digits it is shown with."""
    assert len(shown) == len(expected), (shown, expected)
    for text, value in zip(shown, expected, strict=True):
        decimals = len(text.partition(".")[2])
        assert abs(float(text.replace(",", "")) - value) <= 0.5 * 10**-decimals + 1e-9, (
            text, value)


@pytest.mark.parametrize("name", ["energy_saving.svg", "models_tried.svg",
                                  "cooling_power.svg"])
def test_the_file_is_plain_svg_without_script_or_outside_content(name):
    root = root_of(name)
    assert root.tag == SVG + "svg" and root.find(SVG + "title").text
    for node in root.iter():
        assert node.tag.removeprefix(SVG) not in ("script", "foreignObject", "image", "a", "use")
        assert not [key for key in node.attrib if key.lower().startswith("on") or "href" in key]
    raw = (REPORTS / "figures" / name).read_text(encoding="utf-8")
    assert "javascript:" not in raw and "@import" not in raw
    assert "url(" not in raw
    assert re.findall(r"https?://[^\"]+", raw) == ["http://www.w3.org/2000/svg"]
    assert "@media (prefers-reduced-motion:reduce){*{animation:none!important}}" in raw


def test_the_committed_file_is_what_the_csvs_draw(plot):
    for name, draw in (("energy_saving", plot.saving_drawing),
                       ("models_tried", plot.models_drawing),
                       ("cooling_power", plot.cooling_drawing)):
        assert (REPORTS / "figures" / f"{name}.svg").read_text(encoding="utf-8") == draw(), name


def test_every_dot_of_the_models_is_that_model_s_validation_error(plot):
    expected = []
    for name, models in (("gbm", ["gbm", "gbm_free"]),
                         ("hybrid", ["ridge", "0d_monotone", "0d_free", "ridge_free"]),
                         ("mlp", ["mlp_multi", "mlp_t_j", "ridge_mlp"]),
                         ("checks_final", ["final"])):
        d = pd.read_csv(REPORTS / f"surrogate_{name}_validation_v1.csv")
        if "split" in d:
            d = d[d["split"] == "random"]
        d = d[(d["quantity"] == "T_j_max") & (d["metric"] == "MAE")].set_index("model")
        expected += [float(d.loc[model, "value"]) for model in models]
    root = root_of("models_tried.svg")
    drawn = [plot.MODELS_MIN_K * 10 ** ((float(c.get("cx")) - plot.MODELS_X)
                                        / plot.MODELS_PX_PER_DECADE)
             for c in root.iter(SVG + "circle")]
    assert drawn == pytest.approx(expected, rel=0.001)
    shown = [t.text for t in root.iter(SVG + "text") if t.get("x") and t.text.endswith(" K")
             and not t.text.startswith("target")][4:]  # the first four are the axis ticks
    assert shown == [f"{value:#.2g} K" for value in expected]


def test_the_cooling_bars_are_the_solver_s_parts_and_add_up_to_p_cool(plot):
    cfg = load_config()
    inputs = cfg["golden_rack_inputs"]
    out = solve_rack(inputs, cfg)
    names = ("Outdoor fans", "Building water pump", "Rack coolant pump", "Chiller")
    parts_W = [out[k] for k in ("W_fan_W", "W_pump_fws_W", "W_pump_tcs_W", "W_chiller_W")]
    assert parts_W == sorted(parts_W, reverse=True)  # the order drawn is largest first
    root = root_of("cooling_power.svg")
    W_per_px = parts_W[0] / plot.COOLING_BAR_PX
    drawn_W = [float(r.get("width")) * W_per_px for r in root.iter(SVG + "rect")
               if r.get("class") == "g"]
    assert drawn_W == pytest.approx(parts_W, abs=0.1)
    assert sum(drawn_W) == pytest.approx(out["P_cool_W"], abs=0.5)
    shown = [t.text for t in root.iter(SVG + "text")]
    labels = [f"{value:.0f} W" for value in parts_W]
    assert [s for s in shown if s in names] == list(names)
    assert [s for s in shown if re.fullmatch(r"\d+ W", s)] == labels
    # the fixed words of the title and subtitle
    assert inputs["u"] == 1 and parts_W[0] > 0.5 * out["P_cool_W"]
    assert_shown(numbers(shown[:3]), [120, out["P_cool_W"] / 1e3, inputs["T_amb"],
                                      inputs["T_fws_set"]])
    raw = (REPORTS / "figures" / "cooling_power.svg").read_text(encoding="utf-8")
    assert not re.search(r"TCS|FWS|CDU|golden|P_cool|pPUE", raw, flags=re.I)
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    for name, label in zip(names, labels, strict=True):
        assert f"{name.lower()} {label}" in readme  # the README's alt text


def test_every_number_of_the_twin_matches_the_csv(plot, hours):
    figure = plot.twin_scenes(hours, config("reference_rack.json"))
    for scene, r in zip(figure["scenes"], hours.itertuples(), strict=True):
        text = scene["text"]
        assert scene["name"] == r.scene
        assert text.pop("chiller") == ("ON" if r.W_chiller_W > 0 else "OFF")
        assert_shown(numbers(text.values()), [
            r.P_IT_W / 1e3, r.T_amb, r.T_fws_ret, r.T_fws_set, r.T_j_max, r.P_cool_W / 1e3])
        # the 3D model shows the same hour, solved again
        for key in ("T_j_max", "T_tcs_ret", "T_fws_ret", "s_fan", "W_chiller_W", "P_cool_W"):
            assert scene["scene"][key] == pytest.approx(getattr(r, key), rel=1e-6, abs=1e-6), key


def test_the_page_s_fixed_words_match_the_config():
    page = (REPO_ROOT / "scripts" / "model3d" / "readme_figure.html").read_text(encoding="utf-8")
    cfg = config("reference_rack.json")
    n_gpus = cfg["n_trays"] * cfg["gpus_per_tray"]
    assert f'"AI rack, {n_gpus} GPUs"' in page
    assert f'"GPU chip", "{cfg["gpu_tdp_W"] / 1e3:g} kW rated"' in page
    assert f'"{cfg["T_j_lim_C"]:g} °C limit"' in page


def test_every_number_and_bar_of_the_saving_matches_the_csv(plot, hours, split):
    root = root_of("energy_saving.svg")
    pct, MWh = split["saving_pct"], split["saving_MWh"]
    cases = [(s, w) for s in ("phoenix", "ashburn", "dublin") for w in ("inference", "training")]
    annual = pd.read_csv(REPORTS / "policy_c_v2.csv")
    T_B_C = annual[(annual["policy"] == "B") & (annual["w_class"] == "W32")]["T_fws_set_C"].iloc[0]
    assert_shown(numbers(texts(root)), [
        pct.min(), pct.max(), T_B_C,  # description
        T_B_C, pct.min(), pct.max(), MWh.min(), MWh.max(), hours["W32_hours_over_a_limit"][0],
        hours["W32_hours"][0], *(pct[case] for case in cases), 120, config("annual.json")["year"]])
    bars = [r for r in root.iter(SVG + "rect") if r.get("class") == "g"]
    drawn = [(float(r.get("width")) + 1.5) / plot.SAVING_PX_PER_PCT for r in bars]
    expected = [split.loc[case, part] for case in cases
                for part in ("from_fixed_pct", "from_hourly_pct")]
    assert drawn == pytest.approx(expected, abs=0.001)


def test_the_w32_hour_counts_match_the_annual_table(hours):
    annual = pd.read_csv(REPORTS / "policy_c_v2.csv")
    c = annual[(annual["policy"] == "C") & (annual["w_class"] == "W32")]
    assert hours["W32_hours"].tolist() == [c["hours"].sum()] * 3
    assert hours["W32_hours_over_a_limit"].tolist() == [c["hours_any_uncontrolled"].sum()] * 3


def test_an_hour_over_a_limit_is_counted_with_c2_from_the_dew_point(plot):
    times = pd.to_datetime(list(plot.HOURS.values()))
    ok = {**plot.CASE, **dict.fromkeys(plot.COLUMNS, 1.0),
          **dict.fromkeys([*plot.SOLVER_FLAGS, "C2_uncontrolled"], 0.0), "C2": 1.0}
    hourly = pd.DataFrame([{**ok, "time_local": t} for t in times]
                          + [{**ok, "time_local": times[0], "w_class": "W40", "C1": 1.0}])
    assert set(plot.figure_data(hourly)["W32_hours_over_a_limit"]) == {0}
    hourly.loc[0, "C2_uncontrolled"] = 1.0
    hourly.loc[1, "C1"] = float("nan")
    data = plot.figure_data(hourly)
    assert set(data["W32_hours"]) == {3} and set(data["W32_hours_over_a_limit"]) == {2}


def test_the_csv_is_what_the_dataset_gives(plot, hours):
    if not plot.DATASET.is_file():
        pytest.skip("the policy C dataset is not in the repository")
    fresh = plot.figure_data(pd.read_parquet(plot.DATASET))
    pd.testing.assert_frame_equal(fresh.assign(time_local=fresh["time_local"].astype(str)), hours,
                                  check_dtype=False, rtol=1e-12)
