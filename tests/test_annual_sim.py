"""Day 12 annual simulation of policies A and B (decisions.md D29), offline on synthetic weather.

The real weather CSVs are gitignored, so none of these tests needs them.
"""

import json

import numpy as np
import pandas as pd
import pytest

from dcct.annual.simulate import (
    PROVISIONAL_NOTE,
    RUN_KEYS,
    annual_metadata,
    annual_summary,
    bias_delta,
    check_complete,
    gate_failures,
    gate_info,
    gate_plan,
    gate_weeks,
    plan_runs,
    run_gate,
    set_points,
    solve_all,
    spot_sample,
    status_counts,
    write_reports,
)
from dcct.annual.weather import ANNUAL_CONFIG, csv_path, room_humidity
from dcct.physics.config import load_config
from dcct.physics.solve_rack import FLAGS, REQUIRED_INPUTS

CFG = load_config(ANNUAL_CONFIG)
RACK = load_config()


def synthetic_weather(T_C, RH, start="2025-01-01") -> pd.DataFrame:
    """A ``load_weather``-shaped frame for the given hourly T [°C] and RH [-]."""
    T, RH = np.asarray(T_C, float), np.asarray(RH, float)
    hum = room_humidity(T, RH, RACK)
    return pd.DataFrame({"time_local": pd.date_range(start, periods=len(T), freq="h"),
                         "T_amb": T, "RH_amb": RH, **hum})


def hourly_frame(setpoint: str, n: int = 10, **columns) -> pd.DataFrame:
    """Hand-built solved hours of one run (site a, training) with known values."""
    T_set = {"A": 18.0, "B_W32": 30.0, "B_W40": 38.0}[setpoint]
    frame = pd.DataFrame({
        "site": "a", "workload": "training", "setpoint": setpoint, "biased": False,
        "time_local": pd.date_range("2025-01-01", periods=n, freq="h"), "status": "ok",
        "T_fws_set": T_set, "P_IT_W": 100_000.0, "P_cool_W": 2_000.0, "mode": "free",
        "T_j_max": 80.0, "pPUE_cool": 1.02, "V_tcs_lpm": 180.0, "s_tcs": 0.76,
        "C1": 0.0, "C2": 0.0, "C2_uncontrolled": 0.0, "C3": 0.0, "C4": 0.0, "C5": 0.0,
        "C6": 0.0, "C7": 0.0})
    return frame.assign(**columns)


# --- run table -------------------------------------------------------------------------------

def test_set_points_are_a_18_and_b_at_the_class_limit_minus_2k():
    assert set_points(CFG, RACK) == {"A": 18.0, "B_W32": 30.0, "B_W40": 38.0}


def test_plan_runs_has_the_baseline_runs_and_bias_runs_only_at_the_bias_site():
    weather = {"phoenix": synthetic_weather([20.0] * 6, [0.5] * 6),
               "dublin": synthetic_weather([10.0] * 6, [0.8] * 6)}

    plan = plan_runs(weather, CFG, RACK)

    runs = plan.groupby(RUN_KEYS).size()
    assert len(runs) == 2 * 3 * 2 + 2 * 3  # phoenix: base + bias, dublin: base only
    assert (runs == 6).all()
    assert plan.loc[plan["site"] == "dublin", "biased"].eq(False).all()


def test_plan_runs_shifts_t_amb_only_in_the_bias_run_and_uses_the_controlled_humidity():
    wx = synthetic_weather([20.0, 30.0], [0.9, 0.95])

    plan = plan_runs({"phoenix": wx}, CFG, RACK)

    base, shifted = plan[~plan["biased"]], plan[plan["biased"]]
    assert np.allclose(base["T_amb"].iloc[:2], wx["T_amb"])
    assert np.allclose(shifted["T_amb"].iloc[:2], wx["T_amb"] + CFG["bias"]["dT_amb_K"])
    assert np.allclose(base["RH_room"].iloc[:2], wx["RH_room_controlled"])
    assert np.allclose(shifted["T_dew_C"].iloc[:2], wx["T_dew_C"])  # humidity is not shifted
    assert plan["RH_room"].between(0, 1).all() and (plan["RH_room"] > 0).all()
    assert all(plan[k].dtype == np.float64 for k in REQUIRED_INPUTS)
    assert set(plan["s_tcs"]) == {0.76} and set(plan["V_fws_frac"]) == {1.0}


# --- solving and C2 ----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def solved():
    """6 humid and dry hours at Phoenix, every run (72 solves, Python, one process)."""
    wx = synthetic_weather([25.0] * 6, [0.4, 0.95] * 3)
    hourly, _ = solve_all(plan_runs({"phoenix": wx}, CFG, RACK), RACK, "python", 1)
    return hourly


def test_controlled_c2_is_the_closed_form_from_the_controlled_dew_point(solved):
    margin = RACK["constraints"]["dew_margin_K"]

    closed_form = solved["T_tcs_sup"] < solved["T_dew_controlled_C"] + margin

    assert (solved["C2"] == closed_form.astype(float)).all()


def test_uncontrolled_c2_is_never_below_controlled_and_binds_where_the_cap_hides_it(solved):
    assert (solved["C2_uncontrolled"] >= solved["C2"]).all()
    assert solved["C2_uncontrolled"].sum() > solved["C2"].sum()


def test_policy_b_never_violates_c2_but_policy_a_does_when_the_room_is_humid(solved):
    by_policy = solved.groupby(solved["setpoint"].str[0])["C2_uncontrolled"].sum()
    assert by_policy["B"] == 0 and by_policy["A"] > 0


def test_solved_runs_have_every_hour_ok_and_pass_check_complete(solved):
    check_complete(solved, n_hours=6)
    assert all(v == {"ok": 6} for v in status_counts(solved).values())


# --- completeness (owner addition 1) -----------------------------------------------------------

def test_check_complete_raises_and_names_the_run_when_an_hour_failed():
    hourly = hourly_frame("A").copy()
    hourly.loc[3, "status"] = "runaway"

    with pytest.raises(RuntimeError, match=r"1 failed hours.*runaway.*2025-01-01 03:00"):
        check_complete(hourly, n_hours=10)


def test_check_complete_raises_when_a_run_has_fewer_hours_than_expected():
    with pytest.raises(RuntimeError, match="without 12 rows"):
        check_complete(hourly_frame("A", n=10), n_hours=12)


def test_annual_summary_refuses_a_table_with_a_failed_hour():
    hourly = hourly_frame("A").assign(status=["runaway"] + ["ok"] * 9)
    with pytest.raises(ValueError, match="failed hours"):
        annual_summary(hourly, CFG, RACK)


# --- annual table (owner additions 2 and 4) -------------------------------------------------------

@pytest.fixture
def table():
    c1 = [1.0] * 3 + [0.0] * 7
    hourly = pd.concat([
        hourly_frame("A", C2=[1.0] * 2 + [0.0] * 8, C2_uncontrolled=[1.0] * 5 + [0.0] * 5,
                     mode=["chiller"] * 4 + ["free"] * 6, P_cool_W=5_000.0),
        hourly_frame("B_W32", T_fws_set=35.0, C4=[1.0] + [0.0] * 9, P_IT_W=101_000.0,
                     V_tcs_lpm=[178.0] * 5 + [182.0] * 5),
        hourly_frame("B_W40", C1=c1, C2=[1.0] + [0.0] * 9, T_j_max=91.0, s_tcs=0.76)],
        ignore_index=True)
    return annual_summary(hourly, CFG, RACK).set_index(["policy", "w_class"])


def test_annual_summary_has_a_row_per_policy_and_class_with_b_in_its_own_class_only(table):
    assert set(table.index) == {("A", "W32"), ("A", "W40"), ("B", "W32"), ("B", "W40")}


def test_annual_energy_cost_and_free_cooling_follow_from_the_hourly_powers(table):
    row = table.loc[("A", "W32")]
    assert row["E_IT_MWh"] == pytest.approx(1.0)                    # 10 h × 100 kW
    assert row["E_cool_MWh"] == pytest.approx(0.05)                 # 10 h × 5 kW
    assert row["E_total_MWh"] == pytest.approx(1.05)
    assert row["cost_usd"] == pytest.approx(1.05 * 1000 * RACK["electricity_price_usd_per_kWh"])
    assert row["pPUE_cool_annual_energy"] == pytest.approx(1.05)
    assert row["pPUE_cool_mean_hourly"] == pytest.approx(1.02)
    assert row["free_cooling_hours"] == 6 and row["hours"] == 10


def test_the_p_it_difference_between_policies_is_in_the_table(table):
    assert table.loc[("B", "W32"), "E_IT_MWh"] - table.loc[("A", "W32"), "E_IT_MWh"] \
        == pytest.approx(0.01)


def test_flag_hours_report_both_c2_scenarios_and_c3_for_the_class(table):
    a, b32, b40 = table.loc[("A", "W32")], table.loc[("B", "W32")], table.loc[("B", "W40")]
    assert (a["hours_C2_controlled"], a["hours_C2_uncontrolled"]) == (2, 5)
    assert b40["hours_C1"] == 3 and b40["T_j_max_C"] == 91.0
    assert b32["hours_C4"] == 1
    assert b32["hours_C3"] == 10 and table.loc[("B", "W40"), "hours_C3"] == 0  # 35 > 32 only
    assert a["hours_any_controlled"] == 2 and a["hours_any_uncontrolled"] == 5
    assert b40["hours_any_controlled"] == 3 and b40["hours_any_uncontrolled"] == 3
    assert b32["hours_any_controlled"] == 10  # C3 holds in every hour


def test_flow_and_pump_speed_columns_show_the_drift(table):
    row = table.loc[("B", "W32")]
    assert (row["V_tcs_lpm_min"], row["V_tcs_lpm_mean"], row["V_tcs_lpm_max"]) == (178, 180, 182)
    assert row["s_tcs_mean"] == pytest.approx(0.76)


# --- bias run -----------------------------------------------------------------------------------

def test_bias_delta_is_the_change_in_annual_cooling_energy():
    base = hourly_frame("A", P_cool_W=1_000.0)
    biased = hourly_frame("A", P_cool_W=1_100.0).assign(biased=True)

    out = bias_delta(pd.concat([base, biased], ignore_index=True)).iloc[0]

    assert out["E_cool_base_MWh"] == pytest.approx(0.010)
    assert out["dE_cool_MWh"] == pytest.approx(0.001)
    assert out["dE_cool_pct"] == pytest.approx(10.0)


# --- gate (owner: one week per site before the full runs) -------------------------------------

def planted_week(column: str, start_day: int, delta: float, n_days: int = 30) -> pd.DataFrame:
    T, dew = np.full(n_days * 24, 15.0), np.full(n_days * 24, 5.0)
    target = T if column == "T_amb" else dew
    target[start_day * 24: (start_day + 7) * 24] += delta
    wx = synthetic_weather(T, [0.5] * len(T))
    return wx.assign(T_dew_C=dew) if column != "T_amb" else wx


def test_gate_weeks_pick_the_hottest_the_most_humid_and_the_coldest_week():
    weather = {"phoenix": planted_week("T_amb", 10, +10.0),
               "ashburn": planted_week("T_dew_C", 3, +8.0),
               "dublin": planted_week("T_amb", 20, -10.0)}

    starts = gate_weeks(weather, CFG)

    assert starts == {"phoenix": pd.Timestamp("2025-01-11"), "ashburn": pd.Timestamp("2025-01-04"),
                      "dublin": pd.Timestamp("2025-01-21")}


def test_gate_plan_keeps_baseline_rows_of_the_week_of_each_site():
    weather = {s: synthetic_weather([20.0] * 300, [0.5] * 300) for s in ("phoenix", "dublin")}
    starts = {"phoenix": pd.Timestamp("2025-01-03"), "dublin": pd.Timestamp("2025-01-05")}

    chosen = gate_plan(plan_runs(weather, CFG, RACK), starts, CFG)

    assert len(chosen) == 2 * 168 * 6 and not chosen["biased"].any()
    first = chosen.groupby("site")["time_local"].min()
    assert first["phoenix"] == starts["phoenix"] and first["dublin"] == starts["dublin"]


@pytest.fixture(scope="module")
def gate_result():
    wx = synthetic_weather([30.0, 12.0, 35.0, 25.0], [0.6] * 4)
    plan = plan_runs({"dublin": wx}, CFG, RACK)
    return run_gate(plan, RACK)  # 24 solves with the V5 residuals


def test_gate_passes_on_solved_hours_and_reports_modes_and_flags(gate_result):
    assert gate_failures(gate_result, CFG) == []
    info = gate_info(gate_result)
    assert {"V_tcs_lpm_min", "V_tcs_lpm_max", *(f for f in FLAGS if f != "C3")} <= set(info.columns)
    assert "C3" not in info.columns  # the solver's C3 is at the default class only
    assert len(info) == 2 * 3


def test_gate_records_a_runaway_hour_and_refuses_it():
    wx = synthetic_weather([25.0, 25.0], [0.5, 0.5])
    plan = plan_runs({"dublin": wx}, CFG, RACK).iloc[:2].assign(R_tim_Kcm2W=1.0)  # V6 runaway case

    result = run_gate(plan, RACK)

    assert set(result["status"]) == {"runaway"}
    assert any("2 hours not solved" in f and "runaway" in f for f in gate_failures(result, CFG))


@pytest.mark.parametrize("column, value, message", [
    ("residual_rel", 1e-3, "V5"), ("kappa_max", 1.2, "V13"), ("power_identity_rel", 1e-9, "power"),
    ("status", "runaway", "not solved")])
def test_gate_refuses_a_bad_hour(gate_result, column, value, message):
    bad = gate_result.copy()
    bad.loc[0, column] = value

    failures = gate_failures(bad, CFG)

    assert any(message in f for f in failures)


# --- spot check (owner addition 3) ----------------------------------------------------------------

def strata_frame(rows_per_stratum: int = 200) -> pd.DataFrame:
    keys = [(s, w, p, b) for s in ("phoenix", "ashburn", "dublin")
            for w in ("training", "inference") for p in ("A", "B_W32", "B_W40")
            for b in ([False, True] if s == "phoenix" else [False])]
    return pd.concat([pd.DataFrame({"site": s, "workload": w, "setpoint": p, "biased": b,
                                    "hour": range(rows_per_stratum)}) for s, w, p, b in keys],
                     ignore_index=True)


def test_spot_sample_covers_every_baseline_stratum_evenly_and_leaves_out_the_bias_runs():
    hourly = strata_frame()

    sample = spot_sample(hourly, 1024, seed=1)

    counts = sample.groupby(["site", "workload", "setpoint"]).size()
    assert len(sample) == 1024 and len(counts) == 18
    assert sorted(counts.unique()) == [56, 57] and (counts == 57).sum() == 16
    assert not sample["biased"].any() and sample.index.is_unique


def test_spot_sample_is_reproducible_and_depends_on_the_seed():
    hourly = strata_frame()
    assert spot_sample(hourly, 1024, 1).equals(spot_sample(hourly, 1024, 1))
    assert not spot_sample(hourly, 1024, 1).index.equals(spot_sample(hourly, 1024, 2).index)


# --- files, provenance (owner addition 5) -----------------------------------------------------

def test_reports_are_provisional_until_the_spot_check_passes(tmp_path):
    hourly = pd.concat([hourly_frame("A"), hourly_frame("B_W32"), hourly_frame("B_W40")])
    biased = hourly_frame("A").assign(biased=True)

    write_reports(pd.concat([hourly, biased]), CFG, RACK, 7, tmp_path, provisional=True)
    assert PROVISIONAL_NOTE in (tmp_path / "annual_v7.md").read_text()
    write_reports(pd.concat([hourly, biased]), CFG, RACK, 7, tmp_path, provisional=False)

    assert PROVISIONAL_NOTE not in (tmp_path / "annual_v7.md").read_text()
    assert len(pd.read_csv(tmp_path / "annual_v7.csv")) == 4
    assert (tmp_path / "annual_bias_phoenix_v7.csv").exists()


def test_sidecar_records_provenance_hashes_seed_gate_weeks_and_status_counts(tmp_path):
    hourly = hourly_frame("A").assign(site="phoenix")
    path = csv_path("phoenix", CFG, tmp_path).with_suffix(".json")
    path.write_text(json.dumps({"csv_sha256": "abc123"}))
    started = {"git_commit": "deadbeef", "git_dirty": False, "sha256": {"reference_rack.json": "x"}}

    meta = annual_metadata(hourly, CFG, started, version=3, backend="python", workers=8,
                           wall_s=12.5, gate_starts={"phoenix": pd.Timestamp("2025-07-01")},
                           weather_dir=tmp_path)

    json.dumps(meta, allow_nan=False)  # must be storable
    assert meta["provenance"] == started and meta["weather_csv_sha256"] == {"phoenix": "abc123"}
    assert meta["workload_seed"] == CFG["workload"]["seed"]
    assert len(meta["annual_config_sha256"]) == 64
    assert meta["gate_weeks"] == {"phoenix": "2025-07-01 00:00:00"}
    assert meta["status_counts"] == {"phoenix/training/A/False": {"ok": 10}}
    assert meta["provisional"] is True and meta["spot_check"] is None
