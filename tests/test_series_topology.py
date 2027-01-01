"""Series-topology study, H4 (decisions.md D47): the comparisons and the verdict on made-up
sweeps, and the stored table against the solver."""

import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import FLAGS, solve_rack

S = np.round(np.arange(0.30, 1.001, 0.01), 2)


@pytest.fixture(scope="module")
def study():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_series_topology")


def sweep(n_series, plate_lpm_at_full, T_j_at_full, gap_K=0.0):
    """A made-up sweep: plate flow and pump power by the affinity laws, a cooler chip with speed."""
    T_j = T_j_at_full + 20 * (1 - S)
    out = pd.DataFrame({
        "u": 0.9, "T_fws_set": 30.0, "gpus_in_series": n_series, "s_tcs": S, "status": "ok",
        "V_tcs_lpm": 240 * S, "plate_lpm": plate_lpm_at_full * S, "W_pump_tcs_W": 1000 * S**3,
        "T_j_first": T_j - gap_K, "T_j_last": T_j, "T_j_max": T_j,
        "P_total_W": 1e5 + 1000 * S**3 + 50 * T_j})
    return out.assign(**dict.fromkeys(FLAGS, 0.0))


def rows_of(study, one, two):
    table = study.compare(pd.concat([one, two], ignore_index=True), 0.76)
    return table, table.set_index("comparison")


def test_the_three_comparisons_take_the_lowest_speed_that_reaches_the_reference(study):
    _, r = rows_of(study, sweep(1, 2.0, 60), sweep(2, 4.0, 62, gap_K=5))
    assert r.loc["reference", ["gpus_in_series", "s_tcs"]].tolist() == [1, 0.76]
    assert r.loc["same_speed", ["gpus_in_series", "s_tcs"]].tolist() == [2, 0.76]
    assert r.loc["same_plate_flow", "s_tcs"] == 0.38     # twice the flow per plate at any speed
    assert r.loc["same_chip_temperature", "s_tcs"] == 0.86  # 2 K hotter, 0.2 K per step
    assert (r["gpus_in_series"] == [1, 2, 2, 2, 1, 2]).all()


def test_a_chip_temperature_that_no_speed_reaches_is_reported_and_not_dropped(study):
    table, r = rows_of(study, sweep(1, 2.0, 60), sweep(2, 4.0, 70, gap_K=5))
    assert len(table) == 6
    row = r.loc["same_chip_temperature"]
    assert not row["reached"] and np.isnan(row["s_tcs"]) and np.isnan(row["W_pump_tcs_W"])
    assert r.drop("same_chip_temperature")["reached"].all()


def test_the_best_setting_keeps_inside_every_limit_and_skips_failed_solves(study):
    two = sweep(2, 4.0, 62, gap_K=5)
    two["C1"] = (two["s_tcs"] < 0.70).astype(float)
    two.loc[two["s_tcs"] == 0.70, ["status", "P_total_W"]] = ["out_of_property_range", np.nan]
    _, r = rows_of(study, sweep(1, 2.0, 60), two)
    allowed = two[(two["C1"] == 0) & (two["status"] == "ok")]
    assert r.loc["lowest_total_2", "P_total_W"] == allowed["P_total_W"].min()
    assert r.loc["lowest_total_2", "s_tcs"] >= 0.71


@pytest.mark.parametrize(("T_full", "gap", "expected"), [
    (62, 5, (1, 1)),      # saves at equal plate flow, needs more power at equal temperature
    (55, 5, (1, 0)),      # cooler than the reference: nothing limits it
    (62, 0, (1, 0)),      # the second GPU is not hotter
])
def test_the_verdict_counts_the_conditions(study, T_full, gap, expected):
    solved = pd.concat([sweep(1, 2.0, 60), sweep(2, 4.0, T_full, gap)], ignore_index=True)
    v = study.verdict(study.compare(solved, 0.76), solved)
    assert (v["a_saves_pump_power"], v["b_limited_by_second_gpu"]) == expected
    assert v["conditions"] == 1


def test_more_pump_power_at_equal_plate_flow_is_not_a_saving(study):
    solved = pd.concat([sweep(1, 2.0, 60), sweep(2, 1.6, 62, 5)], ignore_index=True)
    assert study.verdict(study.compare(solved, 0.76), solved)["a_saves_pump_power"] == 0


def test_the_sweep_is_the_one_in_the_rules(study):
    table = study.sweep_inputs(load_config(study.STUDY_CONFIG), load_config())
    assert len(table) == 1278 and not table.duplicated().any()
    assert set(table["gpus_in_series"]) == {1, 2} and set(table["T_amb"]) == {20}
    assert (table["s_tcs"].min(), table["s_tcs"].max()) == (0.3, 1.0)


def test_the_plate_state_of_the_first_gpu_matches_the_solver_in_both_layouts(study):
    cfg = load_config()
    table = study.sweep_inputs(load_config(study.STUDY_CONFIG), cfg)
    for n in (1, 2):
        row = table[(table["gpus_in_series"] == n) & np.isclose(table["s_tcs"], 0.76)].iloc[0]
        inputs = row.to_dict()
        out, config = solve_rack(inputs, cfg), cfg | {"gpus_in_series": n}
        chip = study.plate_state(out, inputs, config)[1]
        assert chip["T_j_C"] == pytest.approx(out["T_j_C"][0], abs=1e-5)


def test_the_stored_table_matches_the_solver(study):
    stored, cfg = pd.read_csv(study.TABLE_CSV), load_config()
    settings = load_config(study.STUDY_CONFIG)
    assert len(stored) == 6 * len(settings["u"]) * len(settings["T_fws_set_C"])
    for row in stored[(stored["u"] == 0.9) & stored["reached"]].itertuples():
        inputs = study.case_inputs(row.u, settings["T_amb_C"], np.array([row.T_fws_set]), cfg)
        out = solve_rack(inputs.iloc[0].to_dict() | {
            "s_tcs": row.s_tcs, "gpus_in_series": row.gpus_in_series}, cfg)
        assert out["W_pump_tcs_W"] == pytest.approx(row.W_pump_tcs_W, rel=1e-9)
        assert out["T_j_max"] == pytest.approx(row.T_j_max, abs=1e-6)
        assert out["T_j_C"][0] == pytest.approx(row.T_j_first, abs=1e-6)
