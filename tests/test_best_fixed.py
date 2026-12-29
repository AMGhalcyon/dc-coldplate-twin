"""The best fixed setting of a year and the split of policy C's saving (decisions.md D41).

A made-up surrogate and solver stand in except in the last test, which runs the committed model.
"""

import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.annual import best_fixed
from dcct.annual.weather import ANNUAL_CONFIG, room_humidity
from dcct.optimize.operational import load_optimize_config
from dcct.physics.config import REPO_ROOT, load_config

CFG = load_config(ANNUAL_CONFIG)
RACK = load_config()
SETTINGS = load_optimize_config() | {"grid": {"T_fws_set": 9, "s_tcs": 5, "V_fws_frac": 3}}
FIXED = load_config(REPO_ROOT / "config" / "best_fixed.json") | {"sample_hours": 4, "shortlist": 5}


def year(n: int = 40) -> pd.DataFrame:
    """Hours of which number 20 binds hardest and is in no sample: it has the highest phi_UA,
    which the made-up surrogate reads and the sample's choice of extremes does not."""
    u, phi = np.full(n, 0.5), np.full(n, 1.0)
    u[7 % n] = 0.9
    phi[20 % n] = 1.4
    return pd.DataFrame({"u": u, "T_amb": np.linspace(0.0, 30.0, n), "T_dew_C": 2.0,
                         "R_tim_Kcm2W": 0.05, "phi_UA": phi, "gpus_in_series": 1})


def fake_predict(model, inputs: pd.DataFrame) -> pd.DataFrame:
    """Power falls as T_fws_set rises; T_j rises with it and with the load."""
    return pd.DataFrame({
        "P_total_W": 1e5 - 100 * inputs["T_fws_set"] + 1e3 * (inputs["s_tcs"] - 0.6) ** 2
        + 1e3 * (inputs["V_fws_frac"] - 0.7) ** 2,
        "T_j_max": 40 + inputs["T_fws_set"] + 30 * inputs["u"] + 40 * (inputs["phi_UA"] - 1),
        "T_tcs_sup": 40.0, "T_tcs_ret": 45.0, "V_tcs_lpm": 150.0, "Re_max": 900.0},
        index=inputs.index)


def test_the_sample_is_evenly_spaced_and_holds_the_extreme_hours():
    hours = year(100)
    hours.loc[3, "T_dew_C"] = 20.0
    hours.loc[11, "T_amb"] = 45.0
    picked = best_fixed.sample_hours(hours, 4)
    assert {0, 99, 7, 3, 11} <= set(picked) and len(picked) <= 8
    assert list(picked) == sorted(set(picked))


def test_an_hour_outside_the_sample_still_binds(monkeypatch):
    monkeypatch.setattr(best_fixed, "predict_candidate", fake_predict)
    hours = year()
    found = best_fixed.search(None, hours, "W32", 1.645, RACK, SETTINGS, FIXED)
    # C1 in hour 20: T_fws_set + 40 + 15 + 16 + z*sigma <= 90, so T_fws_set stays below 19 degC.
    assert 20 not in best_fixed.sample_hours(hours, FIXED["sample_hours"])
    T_top = 90 - 40 - 15 - 16 - 1.645 * SETTINGS["sigma"]["T_j_max"]
    assert found["feasible"] and 18.5 < found["x"][0] <= T_top
    assert found["x"][1] == pytest.approx(0.6, abs=0.05)


def test_the_shortlist_goes_on_while_no_point_of_a_batch_holds_all_year(monkeypatch):
    monkeypatch.setattr(best_fixed, "predict_candidate", fake_predict)
    found = best_fixed.search(None, year(), "W32", 1.645, RACK, SETTINGS,
                              FIXED | {"sample_hours": 1, "shortlist": 1})
    assert found["feasible"] and found["shortlist_rank"] > 1


def test_no_feasible_grid_point_is_reported(monkeypatch):
    def too_hot(model, inputs):
        return fake_predict(model, inputs).assign(T_j_max=200.0)

    monkeypatch.setattr(best_fixed, "predict_candidate", too_hot)
    assert not best_fixed.search(None, year(), "W32", 1.645, RACK, SETTINGS, FIXED)["feasible"]


def solved_like(hours: pd.DataFrame, **columns) -> pd.DataFrame:
    return pd.DataFrame({"status": "ok", "C1": 0.0, "C2": 0.0, "C2_uncontrolled": 0.0, "C3": 0.0,
                         "C4": 0.0, "C5": 0.0, "C6": 0.0, "C7": 0.0,
                         "P_total_W": 1.0}, index=hours.index).assign(**columns)


def test_hours_over_a_limit_count_c2_by_dew_point_and_failed_solves():
    hours = year(4)
    assert best_fixed.hours_over(solved_like(hours, C2=1.0)) == {}
    got = best_fixed.hours_over(solved_like(
        hours, C2_uncontrolled=[1.0, 0, 0, 0], C1=[0, 1.0, np.nan, 0],
        status=["ok", "ok", "not_converged", "ok"]))
    assert got == {"failed_solve": 1, "C1": 1, "C2": 1}


def case_search(monkeypatch, broken_until: int):
    """``best_fixed_case`` with a solver that rejects the first ``broken_until`` settings."""
    monkeypatch.setattr(best_fixed, "predict_candidate", fake_predict)
    calls = []

    def solve(table):
        calls.append(table)
        return table.join(solved_like(table, C1=1.0 if len(calls) <= broken_until else 0.0))

    record, solved = best_fixed.best_fixed_case(None, year(), "W32", RACK, SETTINGS, FIXED, solve)
    return record, solved, calls


def test_z_rises_until_the_solver_accepts_every_hour(monkeypatch):
    record, solved, calls = case_search(monkeypatch, broken_until=2)
    assert record["status"] == "verified" and record["z"] == pytest.approx(1.645 + 2 * 0.5)
    assert [h["broken"] for h in record["history"]] == [{"C1": 40}, {"C1": 40}, {}]
    assert len(calls) == 3 and len(solved) == 40
    assert solved["T_fws_set"].nunique() == 1


def test_a_case_that_fails_after_six_steps_has_no_rows(monkeypatch):
    record, solved, calls = case_search(monkeypatch, broken_until=99)
    assert record["status"] == "failed" and solved is None
    assert len(calls) == 7 and len(record["history"]) == 7


def summary_row(policy: str, w_class: str, E_total: float, over: int = 0) -> dict:
    return {"site": "phoenix", "workload": "training", "policy": policy, "w_class": w_class,
            "E_total_MWh": E_total, "hours_any_uncontrolled": over}


def test_the_saving_over_b_is_split_and_a_missing_case_has_no_split():
    table = pd.DataFrame([summary_row("B", "W32", 100.0), summary_row("F", "W32", 98.0),
                          summary_row("C", "W32", 95.0), summary_row("B", "W40", 102.0, 370),
                          summary_row("C", "W40", 94.0)])
    split = best_fixed.split_table(table).set_index("w_class")
    w32 = split.loc["W32"]
    assert (w32["saving_MWh"], w32["from_fixed_MWh"], w32["from_hourly_MWh"]) == (5.0, 2.0, 3.0)
    assert w32["saving_pct"] == pytest.approx(5.0)
    assert np.isnan(split.loc["W40", "from_fixed_MWh"])
    assert split.loc["W40", "saving_MWh"] == 8.0 and split.loc["W40", "B_hours_over_a_limit"] == 370


def test_the_shares_near_the_limit_and_at_the_bound():
    c = pd.DataFrame({"site": "phoenix", "workload": "training", "w_class": "W32",
                      "T_j_max": [89.95, 89.9, 70.0, 90.0], "T_fws_set": [15.0, 15.005, 15.5, 30]})
    [row] = best_fixed.share_table(c, FIXED).to_dict("records")
    assert row["pct_above_89.9"] == 50.0 and row["pct_at_lower_bound"] == 50.0


def test_the_committed_model_gives_a_setting_the_solver_accepts():
    pytest.importorskip("torch")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        optimizer = importlib.import_module("run_optimizer")
    from dcct.annual.policy_c import hour_table
    from dcct.annual.simulate import solve_all

    T = np.linspace(2.0, 28.0, 6)
    RH = np.full(6, 0.5)
    wx = pd.DataFrame({"time_local": pd.date_range("2025-01-01", periods=6, freq="4h"),
                       "T_amb": T, "RH_amb": RH, **room_humidity(T, RH, RACK)})
    table = hour_table({"dublin": wx}, CFG, RACK)
    hours = table[(table["workload"] == "training") & (table["w_class"] == "W40")].reset_index(
        drop=True)
    record, solved = best_fixed.best_fixed_case(
        optimizer.load_checked_model(), hours, "W40", RACK, SETTINGS, FIXED,
        lambda t: solve_all(t, RACK, "python", 1)[0])
    assert record["status"] == "verified", record["history"]
    assert best_fixed.hours_over(solved) == {} and len(solved) == 6
    assert (solved["T_fws_set"] == record["T_fws_set"]).all()
