"""Policy C annual runs: hours, chunks, the second solve and the reports (decisions.md D41).

Synthetic weather throughout (the real CSVs are gitignored). A stub replaces the optimizer except
in the last test, which runs the committed model.
"""

import importlib
import json

import numpy as np
import pandas as pd
import pytest

from dcct.annual import policy_c
from dcct.annual.simulate import annual_summary, plan_runs, solve_all
from dcct.annual.weather import ANNUAL_CONFIG, room_humidity
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import REQUIRED_INPUTS, solve_rack, solve_rack_batch

CFG = load_config(ANNUAL_CONFIG)
RACK = load_config()
SITES = tuple(CFG["sites"])
T_SET_C = {"W32": 30.0, "W40": 36.0}  # the stub's choice: W40 above the W32 limit of 32 degC


def make_weather(n: int = 3) -> dict[str, pd.DataFrame]:
    out = {}
    for i, site in enumerate(SITES):
        T = np.linspace(5.0, 25.0, n) + i
        RH = np.full(n, 0.4)
        out[site] = pd.DataFrame({"time_local": pd.date_range("2025-01-01", periods=n, freq="h"),
                                  "T_amb": T, "RH_amb": RH, **room_humidity(T, RH, RACK)})
    return out


def stub_solve(records: list[dict]) -> list[dict]:
    """What ``run_optimizer._time_one`` returns, with a fixed setting per class."""
    out = []
    for row in records:
        setting = {"T_fws_set": T_SET_C[row["w_class"]], "s_tcs": 0.76, "V_fws_frac": 1.0}
        solved = solve_rack({k: row[k] for k in REQUIRED_INPUTS} | setting
                            | {"RH_room": 0.7, "w_class": row["w_class"]}, RACK)
        out.append(row | setting | {
            "status": "verified", "fallback": False, "T_amb_outside_dataset": False, "z": 1.645,
            "n_rejected": 0, "slsqp_used": True, "violations": "{}", "history": "[]",
            "seconds": 0.1, "P_total_W": solved["P_total_W"],
            "P_total_surrogate_W": solved["P_total_W"] + 1.0, "mode": solved["mode"]})
    return out


def stub_predict(inputs: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({k: 1.0 for k in policy_c.AUDITED[1:]}, index=inputs.index)


@pytest.fixture(scope="module")
def hours():
    return policy_c.hour_table(make_weather(), CFG, RACK)


@pytest.fixture(scope="module")
def chosen(hours):
    return pd.DataFrame(stub_solve(hours.to_dict("records")))


@pytest.fixture(scope="module")
def hourly_c(hours, chosen):
    return policy_c.assemble(hours, chosen, RACK, stub_predict, workers=1)


@pytest.fixture(scope="module")
def hourly_ab():
    solved, _ = solve_all(plan_runs(make_weather(), CFG, RACK), RACK, "python", 1)
    return solved


@pytest.fixture(scope="module")
def script():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_annual")


# --- the hours --------------------------------------------------------------------------------

def test_hours_are_12_chunks_with_the_load_and_weather_of_policy_a(hours):
    plan = plan_runs(make_weather(), CFG, RACK)
    a = plan[(plan["setpoint"] == "A") & ~plan["biased"]]
    assert len(hours.groupby(["site", "workload", "w_class"])) == 12
    for (site, workload, _), g in hours.groupby(["site", "workload", "w_class"]):
        ref = a[(a["site"] == site) & (a["workload"] == workload)]
        for column in ("u", "T_amb", "T_dew_C", "RH_room"):
            np.testing.assert_array_equal(g[column].to_numpy(), ref[column].to_numpy(), column)
    assert hours[["T_fws_set", "s_tcs", "V_fws_frac"]].isna().all(axis=None)


def test_trial_hours_are_picked_after_the_load_profile():
    full = policy_c.hour_table(make_weather(48), CFG, RACK)
    some = policy_c.trial_hours(full, 4)
    assert set(some.groupby(["site", "workload", "w_class"]).size()) == {4}
    merged = some.merge(full, on=["site", "workload", "w_class", "time_local"], suffixes=("", "_f"))
    assert len(merged) == len(some)
    np.testing.assert_array_equal(merged["u"], merged["u_f"])


# --- chunks -----------------------------------------------------------------------------------

class Crashing:
    """``stub_solve`` that counts its calls and dies after ``limit`` of them."""

    def __init__(self, limit: int = 99):
        self.calls, self.limit = 0, limit

    def __call__(self, records):
        if self.calls == self.limit:
            raise KeyboardInterrupt
        self.calls += 1
        return stub_solve(records)


def test_finished_chunks_are_reused_after_a_crash(hours, tmp_path, capsys):
    with pytest.raises(KeyboardInterrupt):
        policy_c.solve_chunks(hours, tmp_path, Crashing(5), reuse=True)
    assert len(list(tmp_path.glob("*.parquet"))) == 5
    again = Crashing()
    table = policy_c.solve_chunks(hours, tmp_path, again, reuse=True)
    assert again.calls == 7
    pd.testing.assert_frame_equal(table, pd.DataFrame(stub_solve(hours.to_dict("records"))),
                                  check_dtype=False)
    out = capsys.readouterr().out
    assert "chunk 12/12" in out and "reused" in out and "elapsed" in out


def test_without_reuse_every_chunk_is_solved_again(hours, tmp_path):
    policy_c.solve_chunks(hours, tmp_path, stub_solve, reuse=True)
    again = Crashing()
    policy_c.solve_chunks(hours, tmp_path, again, reuse=False)
    assert again.calls == 12


def test_a_leftover_temporary_file_is_not_a_finished_chunk(hours, tmp_path):
    (tmp_path / "phoenix_training_W32.parquet.tmp").write_bytes(b"half")
    solve = Crashing()
    policy_c.solve_chunks(hours, tmp_path, solve, reuse=True)
    assert solve.calls == 12


def test_the_chunk_key_changes_with_commit_config_weather_and_size():
    run = {"git_commit": "a", "git_dirty": False, "sha256": {"optimize.json": "1"}}
    weather = {"phoenix": "w"}
    base = policy_c.chunk_key(run, weather, None)
    assert base == policy_c.chunk_key(dict(run), dict(weather), None)
    others = [policy_c.chunk_key(run | {"git_commit": "b"}, weather, None),
              policy_c.chunk_key(run | {"sha256": {"optimize.json": "2"}}, weather, None),
              policy_c.chunk_key(run, {"phoenix": "x"}, None),
              policy_c.chunk_key(run, weather, 24),
              policy_c.chunk_key(run | {"git_dirty": True}, weather, None)]
    assert len({base, *others}) == 6


def test_a_locked_chunk_file_is_renamed_on_a_later_try(hours, tmp_path, monkeypatch):
    real, failures = policy_c.os.replace, [PermissionError("locked"), PermissionError("locked")]

    def replace(src, dst):
        if failures:
            raise failures.pop()
        real(src, dst)

    monkeypatch.setattr(policy_c.os, "replace", replace)
    monkeypatch.setattr(policy_c.time, "sleep", lambda s: None)
    policy_c.solve_chunks(hours, tmp_path, stub_solve, reuse=True)
    assert len(list(tmp_path.glob("*.parquet"))) == 12 and not failures


def test_no_report_from_a_run_whose_tree_changed_under_it(tmp_path):
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        runner = importlib.import_module("run_policy_c")
    parquet = tmp_path / "policy_c_v1.parquet"
    parquet.with_suffix(".json").write_text(json.dumps({"changed_during_run": True}))
    with pytest.raises(RuntimeError, match="changed during"):
        runner.report(parquet, tmp_path, CFG, RACK)


def test_the_run_records_the_hash_of_every_config_it_reads():
    assert {"reference_rack.json", "sampling_bounds.json", "pg25.csv", "water.csv", "annual.json",
            "optimize.json", "surrogate.json", "surrogate_final.json"} <= set(
        policy_c.run_provenance()["sha256"])


# --- w_class and C2 ---------------------------------------------------------------------------

def test_the_second_solve_gets_the_w_class(hourly_c):
    w40 = hourly_c[hourly_c["w_class"] == "W40"]
    assert (w40["T_fws_set"] > 32).all() and (w40["C3"] == 0).all()
    assert (hourly_c["status"] == "ok").all() and hourly_c["clean"].all()
    assert sorted(hourly_c["setpoint"].unique()) == ["C_W32", "C_W40"]


def test_matlab_gets_w_class_and_rh_room_and_fails_on_c3_without_them(script, hourly_c,
                                                                      monkeypatch):
    sent = []

    def as_matlab(table, backend, workers, chunk_rows, drop=()):
        assert backend == "matlab"
        sent.append(table)
        return solve_rack_batch(table.drop(columns=list(drop)), RACK), []

    monkeypatch.setattr(script, "generate", as_matlab)
    assert script.matlab_compare(hourly_c, 1, 1e-8)[3]
    np.testing.assert_array_equal(sent[0]["w_class"], hourly_c["w_class"])
    np.testing.assert_array_equal(sent[0]["RH_room"], hourly_c["RH_room"])

    monkeypatch.setattr(script, "generate", lambda *a: as_matlab(*a, drop=("w_class",)))
    summary, _, _, passed = script.matlab_compare(hourly_c, 1, 1e-8)
    assert not passed
    assert list(summary.loc[~summary["passed"], "output"]) == ["C3", "feasible"]


def c_hours(n: int = 4, **columns) -> pd.DataFrame:
    """Hand-made assembled hours of one policy C chunk."""
    return pd.DataFrame({
        "site": "phoenix", "workload": "training", "setpoint": "C_W32", "w_class": "W32",
        "biased": False, "time_local": pd.date_range("2025-01-01", periods=n, freq="h"),
        "opt_status": "verified", "status": "ok", "opt_P_total_W": 101e6, "P_total_W": 101e6,
        "P_IT_W": 100e6, "P_cool_W": 1e6, "T_fws_set": 30.0, "mode": "free", "T_j_max": 80.0,
        "pPUE_cool": 1.01, "V_tcs_lpm": 180.0, "s_tcs": 0.7, "W_chiller_W": 0.0,
        "T_tcs_sup": 33.0, "T_tcs_ret": 43.0, "Re_max": 900.0, "T_amb": 20.0, "u": 0.9,
        "violations": "{}", "history": "[]", "n_rejected": 0, "fallback": False, "z": 1.645,
        "T_amb_outside_dataset": False, "P_total_surrogate_W": 101e6, "sur_T_j_max": 80.0,
        "sur_T_tcs_sup": 33.0, "sur_T_tcs_ret": 43.0, "sur_V_tcs_lpm": 180.0, "sur_Re_max": 900.0,
        "C1": 0.0, "C2": 0.0, "C2_uncontrolled": 0.0, "C3": 0.0, "C4": 0.0, "C5": 0.0,
        "C6": 0.0, "C7": 0.0}).assign(**columns)


def test_c2_is_counted_from_the_dew_point_not_from_rh_room():
    assert policy_c.broken(c_hours(C2=[1.0, 0, 0, 0])).tolist() == ["", "", "", ""]
    assert policy_c.broken(c_hours(C2_uncontrolled=[1.0, 0, 0, 0])).tolist() == ["C2", "", "", ""]


@pytest.mark.parametrize(("column", "value", "reason"), [
    ("opt_status", "not_verified", "optimizer: not_verified"),
    ("status", "not_converged", "second solve: not_converged"),
    ("P_total_W", 101.001e6, "P_total differs"),
    ("C1", 1.0, "C1"), ("C3", 1.0, "C3"), ("C7", 1.0, "C7")])
def test_an_hour_is_not_clean_when_any_check_fails(column, value, reason):
    values = c_hours()[column].tolist()
    values[2] = value
    assert policy_c.broken(c_hours(**{column: values})).tolist() == ["", "", reason, ""]


def test_c3_hours_are_counted_per_hour_and_the_set_point_is_the_mean():
    row = annual_summary(c_hours(T_fws_set=[30.0, 33.0, 34.0, 31.0]), CFG, RACK).iloc[0]
    assert row["hours_C3"] == 2 and row["hours_any_uncontrolled"] == 2
    assert row["T_fws_set_C"] == 32.0 and row["policy"] == "C" and row["w_class"] == "W32"


# --- reports ----------------------------------------------------------------------------------

def test_savings_are_against_a_and_against_b_of_the_same_class():
    a = c_hours(2, setpoint="A", P_IT_W=100e6, P_cool_W=30e6, C2_uncontrolled=[1.0, 0])
    b32 = c_hours(2, setpoint="B_W32", P_IT_W=105e6, P_cool_W=10e6)
    b40 = c_hours(2, setpoint="B_W40", P_IT_W=110e6, P_cool_W=8e6, C1=[1.0, 1.0])
    c32 = c_hours(2, P_IT_W=103e6, P_cool_W=7e6)
    table = policy_c.annual_table(c32, pd.concat([a, b32, b40], ignore_index=True), CFG, RACK)
    saving = policy_c.savings_table(table).set_index("baseline")
    assert saving.loc["A", "saving_MWh"] == pytest.approx(2 * (130 - 110))
    assert saving.loc["B", "saving_MWh"] == pytest.approx(2 * (115 - 110))
    assert saving.loc["B", "saving_pct"] == pytest.approx(100 * 5 / 115)
    assert saving.loc["A", "baseline_hours_over_a_limit"] == 1
    assert saving.loc["B", "baseline_hours_over_a_limit"] == 0
    assert set(saving["w_class"]) == {"W32"}
    assert not {"hours_C2_controlled", "hours_any_controlled"} & set(table.columns)


def test_the_audit_is_surrogate_minus_solver_and_outside_hours_are_apart():
    g = c_hours(sur_T_j_max=[80.1, 79.7, 80.0, 90.0],
                T_amb_outside_dataset=[False, False, False, True])
    audit = policy_c.audit_table(g).set_index(["quantity", "hours"])
    inside = audit.loc[("T_j_max", "T_amb inside")]
    assert inside["n"] == 3 and inside["max_abs"] == pytest.approx(0.3)
    assert inside["mean"] == pytest.approx((0.1 - 0.3) / 3)
    assert audit.loc[("T_j_max", "T_amb outside"), "max_abs"] == pytest.approx(10.0)
    assert set(audit.index.get_level_values("quantity")) == set(policy_c.AUDITED)


def test_one_bad_hour_blocks_every_total_and_is_listed(hourly_c, hourly_ab, tmp_path):
    bad = hourly_c.copy()
    bad.loc[1, "opt_status"] = "not_verified"
    bad.loc[1, "history"] = '[{"z": 1.645, "violations": {"C1": 0.02}}]'
    (tmp_path / "policy_c_v1.csv").write_text("an earlier clean report's totals")
    assert not policy_c.write_reports(bad, hourly_ab, CFG, RACK, 1, tmp_path, provisional=True)
    assert not (tmp_path / "policy_c_v1.csv").exists()
    listed = pd.read_csv(tmp_path / "policy_c_v1_not_clean.csv")
    assert len(listed) == 1 and "0.02" in listed.loc[0, "history"]
    text = (tmp_path / "policy_c_v1.md").read_text(encoding="utf-8")
    assert "No annual total" in text and "E_total_MWh" not in text


def test_clean_hours_give_the_three_policies_and_the_savings(hourly_c, hourly_ab, tmp_path):
    assert policy_c.write_reports(hourly_c, hourly_ab, CFG, RACK, 1, tmp_path, provisional=True)
    table = pd.read_csv(tmp_path / "policy_c_v1.csv")
    assert set(table["policy"]) == {"A", "B", "C"}
    assert len(pd.read_csv(tmp_path / "policy_c_savings_v1.csv")) == 3 * 2 * 2 * 2
    text = (tmp_path / "policy_c_v1.md").read_text(encoding="utf-8")
    assert "Provisional" in text and "model-estimated" in text.lower() and "H3" in text


def test_the_baseline_must_cover_the_same_hours(hourly_c, hourly_ab, tmp_path):
    short = hourly_ab[~((hourly_ab["setpoint"] == "A") & (hourly_ab["site"] == "dublin"))]
    with pytest.raises(ValueError, match="baseline"):
        policy_c.write_reports(hourly_c, short, CFG, RACK, 1, tmp_path, provisional=True)


def test_the_baseline_must_have_the_same_weather_and_configs():
    run = {"sha256": {"reference_rack.json": "r", "annual.json": "a", "sampling_bounds.json": "s",
                      "pg25.csv": "p", "water.csv": "w", "optimize.json": "o"}}
    meta = {"weather_csv_sha256": {"phoenix": "h"}, "annual_config_sha256": "a",
            "provenance": {"sha256": {"reference_rack.json": "r", "sampling_bounds.json": "s",
                                      "pg25.csv": "p", "water.csv": "w"}}}
    policy_c.check_comparable(meta, run, {"phoenix": "h"})
    for bad_run, weather in ((run, {"phoenix": "other"}),
                             ({"sha256": run["sha256"] | {"annual.json": "b"}}, {"phoenix": "h"})):
        with pytest.raises(ValueError, match="A/B"):
            policy_c.check_comparable(meta, bad_run, weather)


# --- the committed model ----------------------------------------------------------------------

def test_the_optimizer_path_gives_clean_hours(tmp_path):
    pytest.importorskip("torch")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        optimizer = importlib.import_module("run_optimizer")
    from dcct.optimize.operational import load_optimize_config
    from dcct.surrogate.checks import predict_candidate

    model = optimizer.load_checked_model()
    settings = load_optimize_config() | {"grid": {"T_fws_set": 8, "s_tcs": 6, "V_fws_frac": 5}}
    table = policy_c.hour_table(make_weather(1), CFG, RACK)
    table = table[(table["site"] == "dublin") & (table["workload"] == "training")].reset_index(
        drop=True)
    chosen = policy_c.solve_chunks(
        table, tmp_path,
        lambda records: [optimizer._timed(model, r, RACK, settings) for r in records], reuse=False)
    out = policy_c.assemble(table, chosen, RACK, lambda t: predict_candidate(model, t), workers=1)
    assert out["clean"].all(), out[["opt_status", "violations"]]
    assert json.loads(out.loc[0, "violations"]) == {}
    np.testing.assert_allclose(out["sur_T_j_max"], out["T_j_max"], atol=0.05)


# --- the repair of an unverified hour (D41) ---------------------------------------------------

@pytest.mark.parametrize("accepted_at", [0, 3, 6, 8])
def test_the_cap_changes_only_hours_that_used_every_step(accepted_at, monkeypatch):
    from dcct.optimize import verify
    from dcct.optimize.operational import DECISION, condition, load_optimize_config

    settings = load_optimize_config()
    step = lambda z: round((z - settings["z0"]) / settings["z_step"])  # noqa: E731
    monkeypatch.setattr(verify, "optimize_operation", lambda model, cond, z, cfg, s: {
        "x": [step(z), 0.5, 0.5], "P_total_W": 1.0, "feasible": True, "slsqp_used": True})
    monkeypatch.setattr(verify, "solver_check", lambda x, cond, cfg: (
        dict.fromkeys(verify.SOLVER_OUTPUTS, 1.0),
        {} if x[0] >= accepted_at else {"C1": 0.001}))
    cond = condition(0.9, 20.0, 5.0, "W32", RACK)
    six, eight = (verify.verified_optimum(None, cond, RACK, settings | {"max_z_steps": n})
                  for n in (6, 8))
    if accepted_at <= 6:
        assert six == eight and six["status"] == verify.VERIFIED
    else:
        assert six["status"] == verify.NOT_VERIFIED and eight["status"] == verify.VERIFIED
        assert eight["history"][: len(six["history"])] == six["history"]
        assert [eight[k] for k in DECISION][0] == 8


OLD_HISTORY = [{"z": 1.645, "x": [30.0, 0.76, 1.0], "violations": {"C1": 0.002}}]


def with_one_unverified(hourly: pd.DataFrame, at: int = 1) -> pd.DataFrame:
    out = hourly.copy()
    out.loc[at, ["opt_status", "history", "violations", "clean"]] = [
        "not_verified", json.dumps(OLD_HISTORY), json.dumps({"C1": 0.002}), False]
    return out


def repaired_solve(history: list, calls: list):
    def solve(records):
        calls.extend(records)
        return [r | {"z": 2.145, "history": json.dumps(history)} for r in stub_solve(records)]
    return solve


def test_only_the_unverified_hour_is_optimized_again(hours, hourly_c):
    v1, calls = with_one_unverified(hourly_c), []
    second = lambda t, c: policy_c.assemble(t, c, RACK, stub_predict, workers=1)  # noqa: E731
    out, records = policy_c.repair_hours(v1, hours, repaired_solve(OLD_HISTORY, calls), second)
    assert len(calls) == 1 and calls[0]["time_local"] == v1.loc[1, "time_local"]
    pd.testing.assert_frame_equal(out.drop(index=1), v1.drop(index=1))
    assert out.loc[1, "opt_status"] == "verified" and out["clean"].all()
    assert list(out.columns) == list(v1.columns) and len(out) == len(v1)
    [r] = records
    assert r["old"]["status"] == "not_verified" and r["old"]["violations"] == {"C1": 0.002}
    assert r["new"]["status"] == "verified" and r["new"]["z"] == 2.145
    assert r["new"]["T_fws_set"] == 30.0 and r["site"] == "phoenix"


def test_a_repair_that_does_not_extend_the_old_search_stops(hours, hourly_c):
    other = [OLD_HISTORY[0] | {"x": [31.0, 0.76, 1.0]}]
    with pytest.raises(RuntimeError, match="other search"):
        policy_c.repair_hours(with_one_unverified(hourly_c), hours, repaired_solve(other, []),
                              lambda t, c: policy_c.assemble(t, c, RACK, stub_predict, workers=1))


def test_a_repair_that_is_not_clean_stops(hours, hourly_c):
    def second(table, chosen):
        return policy_c.assemble(table, chosen, RACK, stub_predict, workers=1).assign(clean=False)

    with pytest.raises(RuntimeError, match="not clean"):
        policy_c.repair_hours(with_one_unverified(hourly_c), hours,
                              repaired_solve(OLD_HISTORY, []), second)


def test_the_report_of_a_repaired_year_states_the_original_result(hourly_c, hourly_ab, tmp_path):
    record = {"site": "phoenix", "workload": "training", "w_class": "W40", "time_local": "t",
              "old": {"status": "not_verified", "z": 4.645, "violations": {"C1": 0.0019},
                      "T_fws_set": 40.0, "s_tcs": 0.4, "V_fws_frac": 0.4, "T_j_max": 90.0019,
                      "P_total_W": 9e4},
              "new": {"status": "verified", "z": 5.645, "violations": {}, "T_fws_set": 40.0,
                      "s_tcs": 0.4, "V_fws_frac": 0.4, "T_j_max": 89.9998, "P_total_W": 9e4}}
    repair = {"max_z_steps_before": 6, "max_z_steps": 8, "hours": [record]}
    policy_c.write_reports(hourly_c, hourly_ab, CFG, RACK, 2, tmp_path, provisional=False,
                           repair=repair)
    text = (tmp_path / "policy_c_v2.md").read_text(encoding="utf-8")
    n = len(hourly_c)
    assert f"{n - 1:,} of {n:,} hours were verified" in text
    assert "0.0019 K over" in text and "from 6 to 8" in text and "after seeing the result" in text
    assert "90.0019" in text and "89.9998" in text
