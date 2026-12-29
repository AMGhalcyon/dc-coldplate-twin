"""The README's two SVGs: safe XML, and every number they show against the CSVs and the configs."""

import importlib
import json
import re
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

from dcct.physics.config import REPO_ROOT

SVG = "{http://www.w3.org/2000/svg}"
REPORTS, NAMES = REPO_ROOT / "reports", ("digital_twin.svg", "energy_saving.svg")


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


@pytest.mark.parametrize("name", NAMES)
def test_the_file_is_plain_svg_without_script_or_outside_content(name):
    root = root_of(name)
    assert root.tag == SVG + "svg" and root.find(SVG + "title").text
    for node in root.iter():
        assert node.tag.removeprefix(SVG) not in ("script", "foreignObject", "image", "a", "use")
        assert not [key for key in node.attrib if key.lower().startswith("on") or "href" in key]
    raw = (REPORTS / "figures" / name).read_text(encoding="utf-8")
    assert "javascript:" not in raw and "@import" not in raw
    assert set(re.findall(r"url\((.)", raw)) == {"#"}
    assert re.findall(r"https?://[^\"]+", raw) == ["http://www.w3.org/2000/svg"]
    assert "@media (prefers-reduced-motion:reduce){*{animation:none!important}}" in raw


@pytest.mark.parametrize("name", NAMES)
def test_the_committed_file_is_what_the_csvs_draw(plot, name):
    assert (REPORTS / "figures" / name).read_text(encoding="utf-8") == plot.drawings()[name]


def test_every_number_of_the_twin_matches_the_csv(hours):
    root = root_of("digital_twin.svg")
    scenes = [g for g in root.iter(SVG + "g") if g.get("class", "").startswith("sc ")]
    assert len(scenes) == len(hours) == 3
    for scene, r in zip(scenes, hours.itertuples(), strict=True):
        when = pd.Timestamp(r.time_local)
        shown = texts(scene)
        assert shown[:2] == [r.scene, f"{when.day} {when.month_name()}, {when:%H:%M}"]
        assert ("ON" in shown) == (r.W_chiller_W > 0) and ("OFF" in shown) != ("ON" in shown)
        assert_shown(numbers(shown[2:]), [
            r.T_amb, 100 * r.s_fan, r.T_tcs_ret, r.T_tcs_sup, r.V_tcs_lpm, r.T_fws_ret,
            r.T_fws_set, r.T_j_max, r.T_fws_set, 100 * r.s_tcs, 100 * r.V_fws_frac, r.T_j_max,
            r.P_IT_W / 1e3, 100 * r.u, r.P_cool_W / 1e3, r.W_chiller_W / 1e3, r.W_fan_W / 1e3,
            (r.W_pump_tcs_W + r.W_pump_fws_W) / 1e3, 100 * r.P_cool_W / r.P_total_W])
        root.remove(scene)
    cfg = config("reference_rack.json")
    labels = [t for t in texts(root) if not t.startswith("Pump ")]
    assert_shown(numbers(labels), [
        cfg["n_trays"], cfg["n_trays"] * cfg["gpus_per_tray"], cfg["gpu_tdp_W"] / 1e3,
        cfg["T_j_lim_C"], config("annual.json")["year"]])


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
