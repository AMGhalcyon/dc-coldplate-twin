"""Day 11 annual inputs: weather download/validation, room humidity, workload (decisions.md D28).

Offline except ``test_real_download_*`` (marked slow; local runs only).
"""

import copy
import json
import urllib.parse

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from dcct.annual import weather
from dcct.annual.weather import (
    ANNUAL_CONFIG,
    build_url,
    download_weather,
    load_weather,
    parse_open_meteo,
    range_summary,
    room_humidity,
    validate_weather,
)
from dcct.annual.workload import inference_shape, workload_profile
from dcct.physics.config import load_config
from dcct.physics.constraints import dew_point

CFG = load_config(ANNUAL_CONFIG)
RACK = load_config()
SITES = list(CFG["sites"])
FIRST_UTC = {"phoenix": "2025-01-01 07:00", "ashburn": "2025-01-01 05:00",
             "dublin": "2025-01-01 00:00"}
N_HOURS = 8760


def payload_for(site: str, *, offset_s: int | None = None, n: int = N_HOURS) -> dict:
    """Open-Meteo-shaped response with a smooth year of T and RH = 60 %."""
    s = CFG["sites"][site]
    times = pd.date_range("2025-01-01", periods=N_HOURS, freq="h")
    T = 15 + 10 * np.sin(np.arange(N_HOURS) * 2 * np.pi / 24)
    return {"latitude": s["latitude"] + 0.01, "longitude": s["longitude"] - 0.02,
            "elevation": 331.0,
            "utc_offset_seconds": s["expected_utc_offset_s"] if offset_s is None else offset_s,
            "timezone": s["timezone"],
            "hourly": {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in times][:n],
                       "temperature_2m": T.tolist()[:n],
                       "relative_humidity_2m": [60.0] * n}}


def frame_for(site: str) -> pd.DataFrame:
    return parse_open_meteo(payload_for(site))


# --- time zone (D28, owner item 3) ---------------------------------------------------------------

@pytest.mark.parametrize("site", SITES)
def test_first_local_row_maps_to_the_expected_utc_hour(site):
    df = frame_for(site)

    assert df["time_local"].iloc[0] == pd.Timestamp("2025-01-01 00:00")
    assert df["time_utc"].iloc[0] == pd.Timestamp(FIRST_UTC[site])


@pytest.mark.parametrize("site", SITES)
def test_each_site_has_8760_rows_without_gaps_or_duplicates(site):
    df = frame_for(site)

    validate_weather(df, CFG["sites"][site]["expected_utc_offset_s"], site, CFG)
    assert len(df) == N_HOURS
    assert df["time_local"].is_unique
    assert (df["time_local"].diff().dropna() == pd.Timedelta(hours=1)).all()


@pytest.mark.parametrize("site", SITES)
def test_request_url_pins_model_and_encodes_the_standard_time_zone(site):
    url = build_url(site, CFG)
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)

    assert query["timezone"] == [CFG["sites"][site]["timezone"]]
    assert query["models"] == ["era5"]
    assert query["start_date"] == ["2025-01-01"] and query["end_date"] == ["2025-12-31"]
    assert query["hourly"] == ["temperature_2m,relative_humidity_2m"]
    assert " " not in url and "timezone=Etc%2FGMT" in url  # '+' must be %2B, never a space


def test_phoenix_zone_is_utc_minus_7_and_the_sign_is_checked():
    assert CFG["sites"]["phoenix"]["timezone"] == "Etc/GMT+7"
    assert CFG["sites"]["phoenix"]["expected_utc_offset_s"] == -7 * 3600
    with pytest.raises(ValueError, match="UTC offset"):
        validate_weather(frame_for("phoenix"), +7 * 3600, "phoenix", CFG)


# --- validation ----------------------------------------------------------------------------------

def _drop_hour(df):
    return df.drop(index=100)


def _shift_tail_by_an_hour(df):  # right length, but a gap at row 50
    df.loc[50:, "time_local"] += pd.Timedelta(hours=1)
    return df


def _duplicate_hour(df):
    df.loc[100, "time_local"] = df.loc[99, "time_local"]
    return df


def _set(row, column, value):
    def mutate(df):
        df.loc[row, column] = value
        return df
    return mutate


def _rh_in_percent(df):
    df["RH_amb"] = df["RH_amb"] * 100
    return df


@pytest.mark.parametrize(("what", "mutate", "match"), [
    ("a missing hour", _drop_hour, "rows, expected"),
    ("a gap with the right length", _shift_tail_by_an_hour, "hour sequence breaks at row 50"),
    ("a duplicate hour", _duplicate_hour, "hour sequence breaks at row 100"),
    ("a NaN", _set(7, "T_amb", np.nan), "missing values, first at row 7"),
    ("RH in percent", _rh_in_percent, "RH_amb outside"),
    ("RH of zero", _set(3, "RH_amb", 0.0), "RH_amb outside"),
    ("an absurd temperature", _set(9, "T_amb", 99.0), "T_amb outside"),
])
def test_validation_rejects(what, mutate, match):
    df = mutate(frame_for("dublin"))

    with pytest.raises(ValueError, match=match):
        validate_weather(df, 0, "dublin", CFG)


def test_validation_rejects_a_year_that_does_not_start_at_midnight_on_1_january():
    payload = payload_for("dublin")
    payload["hourly"]["time"] = [t.replace("2025-01-01T00:00", "2025-01-01T01:00", 1)
                                 for t in payload["hourly"]["time"]]

    with pytest.raises(ValueError, match="hour sequence breaks at row 0"):
        validate_weather(parse_open_meteo(payload), 0, "dublin", CFG)


def test_parse_rejects_a_payload_with_missing_or_unequal_arrays():
    payload = payload_for("dublin")
    del payload["hourly"]["relative_humidity_2m"]
    with pytest.raises(ValueError, match="relative_humidity_2m"):
        parse_open_meteo(payload)
    payload = payload_for("dublin", n=10)
    payload["hourly"]["relative_humidity_2m"] = [50.0] * 9
    with pytest.raises(ValueError, match="differ in length"):
        parse_open_meteo(payload)


def test_parse_converts_percent_to_a_fraction():
    assert frame_for("dublin")["RH_amb"].iloc[0] == pytest.approx(0.6)


# --- room humidity: uncontrolled (primary) and controlled scenarios (D28) ------------------------

def test_outdoor_air_at_room_temperature_gives_the_same_relative_humidity_in_both_scenarios():
    room = room_humidity(np.array([24.0]), np.array([0.5]), RACK)

    assert room["RH_room_raw"][0] == pytest.approx(0.5, abs=1e-12)
    assert room["RH_room_controlled"][0] == pytest.approx(0.5, abs=1e-12)
    assert room["T_dew_C"][0] == pytest.approx(dew_point(24.0, 0.5, RACK), abs=1e-12)
    assert room["T_dew_controlled_C"][0] == room["T_dew_C"][0]


def test_round_trip_room_dew_point_equals_outdoor_dew_point():
    T, RH = np.array([5.0, 12.0, 20.0, 24.0, 28.0]), np.array([0.9, 0.7, 0.6, 0.5, 0.45])

    room = room_humidity(T, RH, RACK)

    assert (room["RH_room_raw"] <= 1).all()
    for t_dew, rh in zip(room["T_dew_C"], room["RH_room_raw"], strict=True):
        assert dew_point(RACK["room"]["T_room_C"], rh, RACK) == pytest.approx(t_dew, abs=1e-9)


def test_uncontrolled_scenario_is_not_clipped_and_can_exceed_a_relative_humidity_of_1():
    # Saturated air at 30 °C: dew point 30 °C, above the 24 °C room -> RH at 24 °C above 1.
    room = room_humidity(np.array([30.0]), np.array([1.0]), RACK)

    assert room["T_dew_C"][0] == pytest.approx(30.0, abs=1e-9)
    assert room["RH_room_raw"][0] > 1.0


def test_controlled_scenario_caps_the_relative_humidity_and_the_dew_point_together():
    cap = RACK["room"]["RH_room_max"]
    room = room_humidity(np.array([30.0, 20.0]), np.array([1.0, 0.7]), RACK)

    assert room["RH_room_controlled"][0] == cap
    assert room["T_dew_controlled_C"][0] == pytest.approx(dew_point(24.0, cap, RACK), abs=1e-9)
    # below the cap nothing changes
    assert room["RH_room_controlled"][1] == room["RH_room_raw"][1] < cap
    assert room["T_dew_controlled_C"][1] == room["T_dew_C"][1]


def test_dry_air_is_not_floored_because_only_high_humidity_matters_for_c2():
    room = room_humidity(np.array([42.0]), np.array([0.05]), RACK)

    assert room["RH_room_raw"][0] < RACK["room"]["RH_room_min"]
    assert room["RH_room_controlled"][0] == room["RH_room_raw"][0]
    assert 0 < room["RH_room_controlled"][0]  # still valid input to solve_rack


def test_controlled_relative_humidity_is_always_valid_input_to_solve_rack():
    T, RH = np.meshgrid(np.linspace(-10, 45, 12), np.linspace(0.05, 1.0, 12))

    room = room_humidity(T.ravel(), RH.ravel(), RACK)

    assert ((room["RH_room_controlled"] > 0) & (room["RH_room_controlled"] <= 0.70)).all()


def test_with_the_cap_c2_can_bind_only_below_a_supply_temperature_of_about_20_c():
    cap_dew = dew_point(RACK["room"]["T_room_C"], RACK["room"]["RH_room_max"], RACK)

    assert cap_dew + RACK["constraints"]["dew_margin_K"] == pytest.approx(20.19, abs=0.01)


def test_room_dew_point_rises_with_the_outdoor_dew_point():
    RH = np.linspace(0.1, 1.0, 30)

    room = room_humidity(np.full(30, 18.0), RH, RACK)

    assert (np.diff(room["T_dew_C"]) > 0).all() and (np.diff(room["RH_room_raw"]) > 0).all()


# --- download, cache, provenance (D28, owner item 4) ----------------------------------------------

@pytest.fixture
def cache(tmp_path, monkeypatch):
    """Cache folder whose network call returns synthetic payloads; counts the calls."""
    calls = []

    def fake_fetch(url, timeout_s):
        calls.append(url)
        site = next(s for s in SITES if build_url(s, CFG) == url)
        return payload_for(site)

    monkeypatch.setattr(weather, "fetch_weather", fake_fetch)
    return tmp_path, calls


def test_download_writes_the_csv_and_a_complete_sidecar(cache):
    directory, calls = cache

    status = download_weather("phoenix", CFG, directory)

    sidecar = json.loads((directory / "phoenix_2025.json").read_text())
    assert status == "downloaded" and len(calls) == 1
    assert sidecar["request_url"] == build_url("phoenix", CFG) == calls[0]
    assert sidecar["model"] == "era5"
    assert (sidecar["requested_latitude"], sidecar["requested_longitude"]) == (33.45, -112.07)
    assert sidecar["grid_latitude"] == pytest.approx(33.46)  # returned cell, not the request
    assert sidecar["grid_longitude"] == pytest.approx(-112.09)
    assert sidecar["grid_elevation_m"] == 331.0
    assert sidecar["utc_offset_seconds"] == -25200 and sidecar["rows"] == N_HOURS
    assert sidecar["csv_sha256"] == weather.sha256_file(directory / "phoenix_2025.csv")
    assert pd.Timestamp(sidecar["download_date_utc"]).tzinfo is not None


def test_second_download_is_a_cache_hit_and_force_downloads_again(cache):
    directory, calls = cache
    download_weather("dublin", CFG, directory)

    assert download_weather("dublin", CFG, directory) == "cached"
    assert len(calls) == 1
    assert download_weather("dublin", CFG, directory, force=True) == "downloaded"
    assert len(calls) == 2


def test_failed_validation_writes_nothing(cache, monkeypatch):
    directory, _ = cache
    monkeypatch.setattr(weather, "fetch_weather", lambda url, t: payload_for("dublin", n=8759))

    with pytest.raises(ValueError, match="rows, expected"):
        download_weather("dublin", CFG, directory)

    assert not list(directory.iterdir())


def test_load_adds_room_humidity_and_detects_a_modified_file(cache):
    directory, _ = cache
    download_weather("ashburn", CFG, directory)

    df = load_weather("ashburn", CFG, RACK, directory)

    assert {"T_dew_C", "RH_room_raw", "T_dew_controlled_C", "RH_room_controlled",
            "RH_capped"} <= set(df.columns)
    assert df["RH_room_controlled"].between(0, 0.70).all() and len(df) == N_HOURS
    assert (df["RH_capped"] == (df["RH_room_raw"] > 0.70)).all()
    path = directory / "ashburn_2025.csv"
    path.write_bytes(path.read_bytes().replace(b"2025-01-01 00:00", b"2025-01-01 00:01", 1))
    with pytest.raises(ValueError, match="SHA-256"):
        load_weather("ashburn", CFG, RACK, directory)


def test_load_reports_a_missing_file_with_the_command_to_fix_it(tmp_path):
    with pytest.raises(FileNotFoundError, match="download_weather"):
        load_weather("dublin", CFG, RACK, tmp_path)


def test_range_summary_counts_hours_outside_the_dataset_range():
    df = pd.DataFrame({"T_amb": [-12.0, -10.0, 20.0, 36.0, 45.0, 47.0],
                       "RH_room_raw": [0.1, 0.3, 0.8, 0.5, 1.2, 0.9],
                       "RH_capped": [False, False, True, False, True, True],
                       "T_dew_C": [-5.0, 2.0, 19.0, 10.0, 26.0, 21.0]})

    out = range_summary(df, CFG)

    assert out["hours_T_below_range"] == 1 and out["hours_T_above_range"] == 1
    assert out["hours_T_above_hot"] == 3  # 36, 45, 47 are above 35 °C
    assert out["hours_RH_capped"] == 3 and out["hours_room_dew_above_room_T"] == 1
    assert (out["T_min_C"], out["T_max_C"], out["T_dew_max_C"]) == (-12.0, 47.0, 26.0)


def test_range_check_copies_the_dataset_t_amb_range():
    bounds = load_config(ANNUAL_CONFIG.parent / "sampling_bounds.json")["T_amb"]

    assert CFG["range_check"]["T_amb_min_C"] == bounds["min"]
    assert CFG["range_check"]["T_amb_max_C"] == bounds["max"]


# --- workload ------------------------------------------------------------------------------------

HOURS = np.tile(np.arange(24), 365)


@pytest.mark.parametrize("name", ["training", "inference"])
def test_profile_has_one_value_per_hour_and_respects_its_clip(name):
    u = workload_profile(name, HOURS, CFG)

    lo, hi = CFG["workload"][name]["clip"]
    assert u.shape == (N_HOURS,) and u.min() >= lo and u.max() <= hi


@pytest.mark.parametrize("name", ["training", "inference"])
def test_same_seed_gives_the_same_profile_and_another_seed_a_different_one(name):
    other = copy.deepcopy(CFG)
    other["workload"]["seed"] += 1

    assert np.array_equal(workload_profile(name, HOURS, CFG), workload_profile(name, HOURS, CFG))
    assert not np.array_equal(workload_profile(name, HOURS, CFG),
                              workload_profile(name, HOURS, other))


def test_training_mean_matches_the_clipped_normal_mean():
    p = CFG["workload"]["training"]
    lo, hi = p["clip"]
    a, b = (lo - p["mean"]) / p["sd"], (hi - p["mean"]) / p["sd"]
    expected = (lo * norm.cdf(a) + hi * norm.sf(b) + p["mean"] * (norm.cdf(b) - norm.cdf(a))
                - p["sd"] * (norm.pdf(b) - norm.pdf(a)))

    u = workload_profile("training", HOURS, CFG)

    assert u.mean() == pytest.approx(expected, abs=0.003)  # ~6 sigma of the sample mean
    assert u.std() == pytest.approx(p["sd"], abs=0.003)


def test_inference_shape_peaks_at_15_and_bottoms_out_at_3_in_the_configured_range():
    shape = inference_shape(np.arange(24), CFG)

    assert np.argmax(shape) == 15 and np.argmin(shape) == 3
    assert shape.max() == pytest.approx(0.95) and shape.min() == pytest.approx(0.4)


def test_inference_profile_follows_the_diurnal_shape_on_average():
    u = workload_profile("inference", HOURS, CFG)

    by_hour = np.array([u[HOURS == h].mean() for h in range(24)])
    assert np.argmax(by_hour) == 15 and np.argmin(by_hour) == 3


def test_training_and_inference_use_independent_random_streams():
    flat = {"workload": {**CFG["workload"], "inference": {**CFG["workload"]["inference"],
                                                          "u_min": 0.9, "u_max": 0.9,
                                                          "clip": [0.0, 2.0]}}}
    noise_inf = workload_profile("inference", HOURS, flat) - 0.9
    noise_tr = (workload_profile("training", HOURS, CFG) - 0.9) / 0.05 * 0.03

    assert abs(np.corrcoef(noise_inf, noise_tr)[0, 1]) < 0.05


def test_unknown_profile_name_is_rejected():
    with pytest.raises(ValueError, match="name must be one of"):
        workload_profile("batch", HOURS, CFG)


# --- real download (local only) -----------------------------------------------------------------

@pytest.mark.slow
@pytest.mark.parametrize("site", SITES)
def test_real_download_annual_year_is_complete_and_maps_to_utc(site, tmp_path):
    download_weather(site, CFG, tmp_path)

    df = load_weather(site, CFG, RACK, tmp_path)

    assert len(df) == N_HOURS and df["time_local"].is_unique
    assert df["time_utc"].iloc[0] == pd.Timestamp(FIRST_UTC[site])
    sidecar = json.loads((tmp_path / f"{site}_2025.json").read_text())
    assert sidecar["model"] == "era5" and sidecar["utc_offset_seconds"] == (
        CFG["sites"][site]["expected_utc_offset_s"])
