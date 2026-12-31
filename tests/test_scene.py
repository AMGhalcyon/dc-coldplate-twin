"""Numbers handed to the 3D pages (decisions.md D44): they must be the solver's own."""

import json

import pytest

from dcct.physics.config import load_config
from dcct.physics.solve_rack import solve_rack
from dcct.viz.scene import scene_data, story_values

CFG = load_config()
START = {"u": 0.9, "T_amb": 20.0, "RH_room": 0.5, "T_fws_set": 30.0, "s_tcs": 0.76,
         "V_fws_frac": 1.0, "R_tim_Kcm2W": 0.03, "phi_UA": 1.0, "gpus_in_series": 1}


@pytest.fixture(scope="module")
def story():
    return story_values(START, CFG)


@pytest.fixture(scope="module")
def out():
    return solve_rack(START, CFG)


def test_the_plate_s_steps_add_up_to_the_solver_s_chip_temperature(story, out):
    assert story["chip"]["T_j_C"] == pytest.approx(out["T_j_max"], abs=1e-4)
    T_j_C = out["T_tcs_sup"] + sum(story["steps"].values())
    assert T_j_C == pytest.approx(out["T_j_max"], abs=1e-4)


def test_the_plates_flows_add_up_to_the_pump_s_flow(story, out):
    flow = story["flow"]
    tray = CFG["gpus_per_tray"] * flow["gpu_lpm"] + flow["cpu_lpm"]
    assert CFG["n_trays"] * tray == pytest.approx(out["V_tcs_lpm"], rel=1e-9)
    assert story["plate"]["Re"] == pytest.approx(out["Re_max"], rel=1e-4)


def test_the_air_carries_the_dry_cooler_s_heat(out):
    scene = scene_data(out, START, CFG)
    C_air_WK = 12_000 * out["s_fan"]  # SPEC §5.6: 120 kW at a 10 K rise and full speed
    assert (scene["T_air_out"] - scene["T_amb"]) * C_air_WK == pytest.approx(out["Q_dc_W"])
    off = solve_rack(START | {"T_amb": 45.0}, CFG)
    assert off["s_fan"] == 0 and scene_data(off, START | {"T_amb": 45.0}, CFG)["T_air_out"] == 45.0


def test_the_opened_plate_is_the_first_of_two_in_series():
    inputs = START | {"gpus_in_series": 2}
    out = solve_rack(inputs, CFG)
    scene = scene_data(out, inputs, CFG)
    assert scene["T_j_first"] == out["T_j_C"][0] < scene["T_j_max"] == out["T_j_C"][1]


def test_the_hot_day_needs_the_chiller_and_everything_is_plain_json(story):
    assert story["scene"]["W_chiller_W"] == 0 and story["hot_day"]["W_chiller_W"] > 0
    assert json.loads(json.dumps(story)) == story
    assert story["plate"]["N_ch"] == 120
