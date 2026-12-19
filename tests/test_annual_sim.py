"""Day 12 annual simulation of policies A and B (decisions.md D29), offline on synthetic weather.

The real weather CSVs are gitignored, so none of these tests needs them.
"""

import json

import numpy as np
import pandas as pd
import pytest

from dcct.annual import simulate
from dcct.annual.findings import _c1_lines, chiller_table, findings_markdown, sensitivity_table
from dcct.annual.report import COMPONENTS, monthly_energy, plot_monthly_energy, write_monthly_csv
from dcct.annual.simulate import (
    PROVISIONAL_NOTE,
    RUN_KEYS,
    SENSITIVITY_CONFIG,
    annual_metadata,
    annual_summary,
    bias_delta,
    check_complete,
    gate_failures,
    gate_info,
    gate_plan,
    gate_weeks,
    leakage_sensitivity,
    plan_runs,
    report_table,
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
SENS = load_config(SENSITIVITY_CONFIG)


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
        "u": 0.9, "T_tcs_sup": 20.0, "T_amb": 25.0, "P_total_W": 102_000.0,
        "W_pump_tcs_W": 500.0, "W_pump_fws_W": 600.0, "W_fan_W": 200.0, "W_chiller_W": 700.0,
        "C1": 0.0, "C2": 0.0, "C2_uncontrolled": 0.0, "C3": 0.0, "C4": 0.0, "C5": 0.0,
        "C6": 0.0, "C7": 0.0})
    return frame.assign(**columns)


def three_runs(**policy_a) -> pd.DataFrame:
    """Policies A, B_W32 and B_W40 of one site with round annual energies [MWh, 10 h each]:
    IT 1000 / 1100 / 1250 and cooling 500 / 200 / 150, so W40 uses 100 MWh more than W32.
    Pumps 30 and fans 50 MWh in every run; the chiller is the rest of the cooling."""
    runs = [hourly_frame("A", P_cool_W=50e6, P_IT_W=100e6, **policy_a),
            hourly_frame("B_W32", P_IT_W=110e6, P_cool_W=20e6),
            hourly_frame("B_W40", P_IT_W=125e6, P_cool_W=15e6)]
    return (pd.concat(runs, ignore_index=True)
            .assign(P_total_W=lambda d: d["P_IT_W"] + d["P_cool_W"], W_pump_tcs_W=1e6,
                    W_pump_fws_W=2e6, W_fan_W=5e6,
                    W_chiller_W=lambda d: d["P_cool_W"] - 8e6))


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
    hourly = three_runs()
    biased = three_runs().assign(biased=True)

    write_reports(pd.concat([hourly, biased]), CFG, RACK, 7, tmp_path, provisional=True)
    assert PROVISIONAL_NOTE in (tmp_path / "annual_v7.md").read_text()
    write_reports(pd.concat([hourly, biased]), CFG, RACK, 7, tmp_path, provisional=False)

    text = (tmp_path / "annual_v7.md").read_text()
    assert PROVISIONAL_NOTE not in text
    assert "| a | training | A | — |" in text and "| A | W40 |" not in text
    assert len(pd.read_csv(tmp_path / "annual_v7.csv")) == 4  # the CSV keeps both A rows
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


# --- policy A once, findings, leakage sensitivity (owner review 2026-12-19) ----------------------

def test_repeat_marks_the_copy_of_policy_a_under_the_later_class(table):
    assert table["repeat"].to_dict() == {("A", "W32"): False, ("A", "W40"): True,
                                         ("B", "W32"): False, ("B", "W40"): False}


def test_report_table_shows_policy_a_once_with_a_dash(table):
    shown = report_table(table.reset_index())

    assert list(shown["policy"]) == ["A", "B", "B"]
    assert list(shown["w_class"]) == ["—", "W32", "W40"]
    assert "repeat" not in shown.columns


def test_report_table_refuses_to_collapse_a_policy_a_that_depends_on_the_class(table):
    full = table.reset_index()
    full.loc[(full["policy"] == "A") & (full["w_class"] == "W40"), "hours_C3"] = 5

    with pytest.raises(ValueError, match="differs between W-classes"):
        report_table(full)


def findings_of(hourly: pd.DataFrame, sens=None) -> str:
    return findings_markdown(annual_summary(hourly, CFG, RACK), hourly, sens)


def test_findings_give_the_leakage_of_each_step_and_the_net_of_w40_over_w32():
    text = findings_of(three_runs())

    assert "+100.0 MWh (+10.0 %) from A to B_W32 and +250.0 MWh (+25.0 %) from A to B_W40" in text
    assert "step W32 to W40 alone is +150.0 MWh, the same at every site" in text
    assert "a +100.0 MWh (+7.7 %)" in text
    assert "already free-cools 10 of 10 h and uses 200.0 MWh of cooling" in text
    assert "saves at most that (50.0 MWh), less than the 150.0 MWh of leakage" in text


def test_findings_say_when_pue_and_total_energy_pick_different_set_points():
    text = findings_of(three_runs())

    assert "pPUE favours W40 (1.120 against 1.182), but W32 uses 100.0 MWh less in total" in text
    assert "disagree in 1 of 1 cases" in text


def test_findings_say_that_tj_and_e_it_are_equal_across_sites_and_c1_follows_the_load():
    u = np.linspace(0.90, 1.0, 10)
    exact = hourly_frame("B_W40", u=u, C1=(u >= 0.98).astype(float))
    loose = hourly_frame("B_W40", u=u, C1=[1.0] + [0.0] * 8 + [1.0])

    assert "2 h at a (20.0 % of the year)" in _c1_lines(exact)[0]
    assert "exactly the hours with u ≥ 0.989" in _c1_lines(exact)[0]
    assert "not only a load effect" in _c1_lines(loose)[0]
    assert _c1_lines(hourly_frame("B_W40")) == []
    assert "T_j,max 0 K, E_IT 0 MWh" in findings_of(three_runs())


def test_findings_put_the_c2_hours_of_policy_a_at_low_load():
    a = dict(u=[0.4] * 3 + [1.0] * 7, C2=[1.0] * 3 + [0.0] * 7, C2_uncontrolled=[1.0] * 10,
             T_tcs_sup=[19.0] * 3 + [21.0] * 7)

    text = findings_of(three_runs(**a))

    assert ("C2 binds only in policy A; controlled: only at low load, uncontrolled: at all loads"
            in text)
    assert "Controlled humidity, hours:** a: training 3" in text
    assert "Uncontrolled humidity, hours:** a: training 10." in text
    assert "span u = 0.40 to 1.00" in text
    assert "mean load is u = 0.40 (at most 0.40) against 0.82" in text
    assert "(1.0 K at u ≤ 0.5, 3.0 K at u > 0.9)" in text
    assert "Policy B has 0 C2 hours (controlled) and 0 (uncontrolled)" in text


def biased_runs(**b32) -> pd.DataFrame:
    shifted = three_runs().assign(biased=True, T_amb=26.0)
    shifted["P_cool_W"] *= 1.2
    for column, value in b32.items():
        shifted.loc[shifted["setpoint"] == "B_W32", column] = value
    return shifted.assign(P_total_W=lambda d: d["P_IT_W"] + d["P_cool_W"])


def test_findings_give_the_change_of_the_savings_under_the_temperature_shift():
    text = findings_of(pd.concat([three_runs(), biased_runs()], ignore_index=True))

    assert "with T_amb +1.0 K" in text
    assert "rises by 20.0 to 20.0 %" in text
    assert "in cooling energy 300.0 → 360.0 MWh (+20.0 %)" in text
    assert "in total energy 200.0 → 260.0 MWh (+30.0 %)" in text
    assert "B_W32 < B_W40 < A without and with the shift: unchanged" in text


def test_findings_flag_a_changed_order_of_the_set_points():
    text = findings_of(pd.concat([three_runs(), biased_runs(P_cool_W=400e6)], ignore_index=True))

    assert "CHANGED" in text


def sens_rows(**totals) -> pd.DataFrame:
    """``leakage_sensitivity``-shaped rows of one site: variant -> (B_W32, B_W40) totals [MWh]."""
    return pd.DataFrame([
        {"variant": v, "site": "s", "setpoint": sp, "E_IT_MWh": 0.0, "E_cool_MWh": 0.0,
         "E_total_MWh": e, "T_j_max_C": 80.0, "hours_C1": 0}
        for v, pair in totals.items() for sp, e in zip(("B_W32", "B_W40"), pair, strict=True)])


def test_sensitivity_table_flags_a_changed_winner_and_lists_the_default_first():
    out = sensitivity_table(sens_rows(v=(100.0, 99.0), default=(100.0, 101.0)))

    assert list(out["variant"]) == ["default", "v"]
    assert list(out["flips"]) == [False, True]
    assert list(out["lower_total"]) == ["B_W32", "B_W40"]
    assert out["diff_MWh"].tolist() == [1.0, -1.0]


def test_findings_report_flipping_and_stable_rankings_and_a_missing_sensitivity():
    hourly = three_runs()

    flipped = findings_of(hourly, sens_rows(default=(100.0, 101.0), v=(100.0, 99.0)))
    stable = findings_of(hourly, sens_rows(default=(100.0, 101.0), v=(100.0, 102.0)))

    assert "flip against the default: s v (B_W40 lower)" in flipped
    assert "s: B_W32 lower under default; B_W40 lower under v." in flipped
    assert "No ranking flips in any variant." in stable
    assert "Same set point wins in every variant: s." in stable
    assert "depends on the leakage parameters: s." in flipped
    assert "Not run" in findings_of(hourly)


@pytest.fixture(scope="module")
def sensitivity(solved):
    return leakage_sensitivity(solved, SENS, RACK, workers=1)


def test_leakage_sensitivity_solves_the_b_set_points_of_the_training_workload_again(
        sensitivity, solved):
    base = solved[~solved["biased"] & (solved["workload"] == "training")
                  & solved["setpoint"].str.startswith("B")]

    default = sensitivity[sensitivity["variant"] == "default"].set_index("setpoint")

    assert set(sensitivity["variant"]) == {"default", *SENS["variants"]}
    assert len(sensitivity) == 5 * 2  # default and four variants, two set points
    assert default["E_total_MWh"].sum() == pytest.approx(base["P_total_W"].sum() * 1e-6)


def test_the_leakage_fraction_moves_the_it_energy_both_ways_and_beta_changes_it(sensitivity):
    e_it = sensitivity.pivot(index="setpoint", columns="variant", values="E_IT_MWh")

    assert (e_it["f_leak=0.20"] > e_it["default"]).all()
    assert (e_it["f_leak=0.05"] < e_it["default"]).all()
    assert (e_it["beta_perK=0.03"] != e_it["default"]).all()
    assert (e_it["beta_perK=0.01"] != e_it["default"]).all()


def test_leakage_sensitivity_is_the_same_with_more_workers(sensitivity, solved):
    assert leakage_sensitivity(solved, SENS, RACK, workers=2).equals(sensitivity)


def test_leakage_sensitivity_refuses_a_failed_hour(solved, monkeypatch):
    real = simulate.solve_rack_batch

    def fails_once(chunk, cfg):
        out = real(chunk, cfg)
        out.loc[0, "status"] = "runaway"
        return out

    monkeypatch.setattr(simulate, "solve_rack_batch", fails_once)

    with pytest.raises(RuntimeError, match="failed hours"):
        leakage_sensitivity(solved, SENS, RACK, workers=1)


def test_leakage_sensitivity_names_an_unknown_config_key(solved):
    spec = {**SENS, "variants": {"x": {"key": "leakage.nope", "value": 1.0}}}

    with pytest.raises(KeyError):
        leakage_sensitivity(solved, spec, RACK, workers=1)


# --- monthly energy figure and H1 (Day 13; decisions.md D29) ------------------------------------

def test_monthly_energy_components_add_up_to_cooling_plus_the_added_leakage():
    out = monthly_energy(three_runs()).set_index("setpoint")

    assert out.loc["A", "pumps_MWh"] == pytest.approx(30.0)      # 10 h × 3 MW
    assert out.loc["A", "fans_MWh"] == pytest.approx(50.0)       # 10 h × 5 MW
    assert out.loc["B_W32", "chiller_MWh"] == pytest.approx(120.0)  # (20 − 8) MW × 10 h
    total = out[[f"{c}_MWh" for c in COMPONENTS]].sum(axis=1)
    assert total["A"] == pytest.approx(500.0)       # cooling only: A is the baseline
    assert total["B_W32"] == pytest.approx(200.0 + 100.0)   # cooling + 100 MWh more IT than A
    assert total["B_W40"] == pytest.approx(150.0 + 250.0)


def test_added_leakage_is_zero_for_policy_a_and_the_it_difference_for_b():
    out = monthly_energy(three_runs()).set_index("setpoint")["added_leakage_MWh"]

    assert out["A"] == 0.0
    assert out["B_W32"] == pytest.approx(100.0) and out["B_W40"] == pytest.approx(250.0)


def test_stack_height_difference_between_set_points_is_the_total_energy_difference():
    hourly = three_runs()
    stacks = monthly_energy(hourly).set_index("setpoint")[[f"{c}_MWh" for c in COMPONENTS]]
    totals = hourly.groupby("setpoint")["P_total_W"].sum() * 1e-6

    assert stacks.sum(axis=1)["B_W40"] - stacks.sum(axis=1)["B_W32"] == pytest.approx(
        totals["B_W40"] - totals["B_W32"])


def test_monthly_energy_splits_the_hours_by_month():
    january_hours = 31 * 24
    out = monthly_energy(hourly_frame("A", n=january_hours + 56)).set_index("month")

    assert list(out.index) == [1, 2]
    assert out.loc[1, "pumps_MWh"] == pytest.approx(january_hours * 1100e-6)
    assert out.loc[2, "pumps_MWh"] == pytest.approx(56 * 1100e-6)


def test_monthly_energy_leaves_out_the_bias_runs_and_refuses_failed_hours():
    both = pd.concat([three_runs(), biased_runs()], ignore_index=True)

    assert monthly_energy(both).equals(monthly_energy(three_runs()))
    with pytest.raises(ValueError, match="failed hours"):
        monthly_energy(three_runs().assign(status="runaway"))


def twelve_sites(scale: float = 1.0) -> pd.DataFrame:
    """Monthly energies for two sites × two workloads, the second site at ``scale``."""
    frames = [three_runs().assign(site=site, workload=workload)
              .assign(W_chiller_W=lambda d, s=s: d["W_chiller_W"] * s)
              for site, s in (("phoenix", 1.0), ("dublin", scale))
              for workload in ("training", "inference")]
    return monthly_energy(pd.concat(frames, ignore_index=True))


def test_figure_is_written_with_one_shared_y_axis_and_states_its_baseline(tmp_path):
    path = tmp_path / "figures" / "monthly.png"

    fig = plot_monthly_energy(twelve_sites(0.5), CFG, path, "annual_monthly_v1.csv")

    assert path.stat().st_size > 0
    limits = {ax.get_ylim() for ax in fig.axes if ax.get_visible() and ax.has_data()}
    assert len(limits) == 1
    tallest = twelve_sites(0.5).filter(like="_MWh").sum(axis=1).max()
    assert next(iter(limits))[1] >= tallest
    caption = " ".join(t.get_text() for t in fig.texts)
    assert "Energy above policy A's IT; A's added leakage is 0 by definition" in caption
    assert "left to right: A, B_W32, B_W40" in caption
    assert "Data: annual_monthly_v1.csv" in caption


def test_every_panel_names_the_bar_order_under_the_first_month(tmp_path):
    fig = plot_monthly_energy(twelve_sites(), CFG, tmp_path / "m.png", "m.csv")

    panels = [ax for ax in fig.axes if ax.has_data()]
    assert len(panels) == 4
    for ax in panels:
        assert [t.get_text() for t in ax.texts] == ["A · W32 · W40"]
        assert ax.texts[0].get_position()[0] == 0.6  # left edge of the first January bar


def test_figure_refuses_a_negative_stack_part(tmp_path):
    monthly = twelve_sites().assign(added_leakage_MWh=-1.0)

    with pytest.raises(ValueError, match="negative"):
        plot_monthly_energy(monthly, CFG, tmp_path / "x.png", "x.csv")


def chiller_runs(site: str, chiller_hours: dict[str, int], workload="training") -> pd.DataFrame:
    """Ten-hour runs of one site: the given number of chiller hours (1 MW each) per set point."""
    frames = []
    for setpoint, k in chiller_hours.items():
        modes = ["partial"] * k + ["free"] * (10 - k)
        frames.append(hourly_frame(setpoint, site=site, workload=workload, mode=modes,
                                   W_chiller_W=[1e6] * k + [0.0] * (10 - k)))
    return pd.concat(frames, ignore_index=True)


def test_chiller_table_gives_hours_energy_and_the_change_against_policy_a():
    out = chiller_table(chiller_runs("dublin", {"A": 8, "B_W32": 2, "B_W40": 0})
                        ).set_index("setpoint")

    assert list(out["chiller_hours"]) == [8, 2, 0]
    assert list(out["chiller_MWh"]) == [8.0, 2.0, 0.0]
    assert out.loc["B_W32", "chiller_hours_vs_A_pct"] == pytest.approx(-75.0)
    assert out.loc["B_W40", "chiller_MWh_vs_A_pct"] == pytest.approx(-100.0)
    assert out.loc["A", "chiller_hours_vs_A_pct"] == 0.0


def test_h1_is_judged_as_more_than_half_of_policy_a_hours_for_dublin_and_ashburn_only():
    hourly = pd.concat([chiller_runs("dublin", {"A": 10, "B_W32": 5, "B_W40": 4}),
                        chiller_runs("phoenix", {"A": 10, "B_W32": 10, "B_W40": 9})],
                       ignore_index=True)

    text = findings_of(hourly)

    assert ('"warm-water operation (W32/W40) removes most chiller hours in Dublin and Ashburn"'
            in text)
    assert "### 7. Chiller hours and chiller energy (H1)" in text
    assert "holds in 1 of 2 cases" in text                 # phoenix is not counted
    assert "dublin training B_W32 (50.0 % of policy A's chiller hours removed)" in text
    assert "phoenix training B_W32 (" not in text


def test_monthly_csv_has_one_row_per_run_and_month_and_the_policy_names(tmp_path):
    path = tmp_path / "out" / "monthly.csv"
    monthly = twelve_sites()

    write_monthly_csv(monthly, path)

    table = pd.read_csv(path)
    assert list(table.columns) == ["site", "workload", "policy", "month", "pumps_MWh", "fans_MWh",
                                   "chiller_MWh", "added_leakage_MWh"]
    assert len(table) == 2 * 2 * 3 * 1  # the test runs fall in one month
    assert set(table["policy"]) == {"A", "B_W32", "B_W40"}
    assert table.drop(columns=["site", "workload", "policy"]).to_numpy() == pytest.approx(
        monthly.drop(columns=["site", "workload", "setpoint"]).to_numpy())
