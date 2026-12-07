"""Config files parse and carry the SPEC §7 / §9 values."""

import json
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


def _load(name):
    return json.loads((CONFIG_DIR / name).read_text())


def test_reference_rack_matches_spec_section_7():
    cfg = _load("reference_rack.json")
    assert cfg["gpu_tdp_W"] == 1400
    assert cfg["n_trays"] * cfg["gpus_per_tray"] == 72
    it_kW = cfg["n_trays"] * (
        cfg["gpus_per_tray"] * cfg["gpu_tdp_W"] + cfg["cpus_per_tray"] * cfg["cpu_power_W"]
    )
    assert (it_kW + cfg["q_other_liquid_W"]) / 1e3 == 120.0


def test_design_defaults_match_appendix_a():
    cfg = _load("reference_rack.json")
    assert cfg["gpus_in_series"] in (1, 2)
    assert cfg["design"]["v_tcs_lpm"] == cfg["design_flow_lpm_per_kW"] * 120
    assert cfg["design"]["T_fws_sup_C"] == 32


def test_plate_block_has_spec_5_2_defaults():
    plate = _load("reference_rack.json")["plate"]
    assert plate["nu_model"] in ("hausen", "fully_developed")
    assert plate["K_plate"] == 3.0
    assert plate["d_port_m"] == 0.006
    assert plate["Re_laminar_max"] < plate["Re_turbulent_min"]


def test_sampling_bounds_are_ordered():
    bounds = _load("sampling_bounds.json")
    for name, spec in bounds.items():
        if "min" in spec:
            assert spec["min"] < spec["max"], name
    assert bounds["gpus_in_series"]["values"] == [1, 2]
