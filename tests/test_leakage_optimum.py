"""Leakage-optimum study (decisions.md D42): the optimum and best allowed setting on made-up
curves, the stored table against the solver, and the figure against the stored table."""

import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack

T = np.arange(15.0, 45.25, 0.25)


@pytest.fixture(scope="module")
def study():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_leakage_optimum")


def curve(IT, fan, chiller, C1_from=None):
    """A made-up curve whose parts sum to the total; C1 broken from ``C1_from`` up."""
    out = pd.DataFrame({"T_fws_set": T, "P_IT_W": IT, "W_pump_tcs_W": 500.0,
                        "W_pump_fws_W": 700.0, "W_fan_W": fan, "W_chiller_W": chiller,
                        "mode": "free", "T_j_max": T + 48.0})
    out["P_total_W"] = out[["P_IT_W", "W_pump_tcs_W", "W_pump_fws_W", "W_fan_W",
                            "W_chiller_W"]].sum(axis=1)
    out["C1"] = 0.0 if C1_from is None else (T >= C1_from).astype(float)
    for flag in ("C2", "C4", "C5", "C6", "C7"):
        out[flag] = 0.0
    return out


def test_an_interior_optimum_is_found_with_its_slopes(study):
    r = study.curve_summary(curve(1e5 + 20 * T, 20 * (45 - T) + (T - 30) ** 2, 0.0), 0.001)
    assert r["opt_T_fws_set"] == 30 and r["opt_interior"] and r["opt_at_bound"] == ""
    assert r["n_local_minima"] == 1 and r["allowed_is_optimum"]
    assert r["slope_P_IT_WK"] == pytest.approx(20) and r["falling_part"] == "fan"
    parts = sum(r[f"slope_{k}_WK"] for k in ("P_IT", "W_pump", "W_fan", "W_chiller"))
    assert r["slope_P_total_WK"] == pytest.approx(parts)


@pytest.mark.parametrize(("sign", "where", "bound"), [(1, 15.0, "low"), (-1, 45.0, "high")])
def test_an_optimum_at_a_bound_is_not_interior(study, sign, where, bound):
    r = study.curve_summary(curve(1e5 + sign * 100 * T, 0.0, 0.0), 0.001)
    assert (r["opt_T_fws_set"], r["opt_at_bound"], r["opt_interior"]) == (where, bound, False)


def test_the_chip_limit_gives_a_best_allowed_setting_that_is_not_an_optimum(study):
    r = study.curve_summary(curve(1e5, 100 * (45 - T), 0.0, C1_from=42.0), 0.001)
    assert r["opt_T_fws_set"] == 45 and r["allowed_T_fws_set"] == 41.75
    assert not r["allowed_is_optimum"] and r["C1_from_C"] == 42.0


def test_the_chiller_off_temperature_and_the_flat_band(study):
    r = study.curve_summary(curve(1e5, (T - 30) ** 2, np.where(T < 26.5, 50.0, 0.0)), 0.001)
    assert r["chiller_off_C"] == 26.5
    assert r["band_lo_C"] < 30 < r["band_hi_C"]


def test_the_stored_optima_match_the_solver(study):
    summary = pd.read_csv(study.SUMMARY_CSV)
    cfg = load_config()
    rows = summary[(summary["case"] == "default") & (summary["u"] == 0.9)
                   & summary["T_amb"].isin([10, 20, 30])]
    assert len(rows) == 3
    for row in rows.itertuples():
        inputs = study.case_inputs(row.u, row.T_amb, np.array([row.opt_T_fws_set]), cfg)
        out = solve_rack(inputs.iloc[0].to_dict(), cfg)
        assert out["P_total_W"] == pytest.approx(row.opt_P_total_W, rel=1e-9)
        assert out["T_j_max"] == pytest.approx(row.opt_T_j_max, abs=1e-6)


def test_the_leakage_cases_change_only_their_value_and_match_the_solver(study):
    cfg = load_config()
    settings = load_config(study.STUDY_CONFIG)
    cases = study.study_cases(settings, load_config(study.SENSITIVITY_CONFIG))
    assert len(cases) == 48
    summary = pd.read_csv(study.SUMMARY_CSV).set_index(study.KEYS)
    for case in (c for c in cases if c["u"] == 0.9 and c["T_amb"] == 20):
        changed = study.case_config(case, cfg)["leakage"]
        if case["case"] != "default":
            assert changed[case["key"].split(".")[1]] == case["value"]
        row = summary.loc[(case["case"], 0.9, 20)]
        assert (row["beta_perK"], row["f_leak"]) == (changed["beta_perK"], changed["f_leak"])
        inputs = study.case_inputs(0.9, 20, np.array([row["opt_T_fws_set"]]), cfg)
        out = solve_rack(inputs.iloc[0].to_dict(), study.case_config(case, cfg))
        assert out["P_total_W"] == pytest.approx(row["opt_P_total_W"], rel=1e-9)
    assert cfg == load_config()


def test_the_figure_marks_the_stored_points_and_dashes_the_part_over_the_limit(study):
    curves, summary = pd.read_csv(study.CURVES_CSV), pd.read_csv(study.SUMMARY_CSV)
    fig = study.figure(curves, summary)
    lines = {line.get_gid(): line for ax in fig.axes for line in ax.lines if line.get_gid()}
    s = summary[(summary["case"] == "default") & (summary["u"] == 0.9)].set_index("T_amb")
    for T_amb in (10, 20, 30):
        x, y = lines[f"optimum_{T_amb}"].get_xydata()[0]
        assert (x, y) == pytest.approx(
            (s.loc[T_amb, "opt_T_fws_set"], s.loc[T_amb, "opt_P_total_W"] / 1000))
    assert "optimum_40" not in lines
    limit = lines["limit_40"]
    assert limit.get_xydata()[0][0] == s.loc[40, "allowed_T_fws_set"]
    assert limit.get_markerfacecolor() == "white"
    for T_amb in (10, 20, 30, 40):
        over = lines[f"over_{T_amb}"]
        assert over.get_linestyle() == "--"
        assert over.get_xdata()[1] == s.loc[T_amb, "C1_from_C"]
    assert lines["chiller_off"].get_xdata()[0] == s.loc[20, "chiller_off_C"]
    assert fig.axes[1].get_xlim()[0] == pytest.approx(24.0)
    study.plt.close(fig)


def test_no_text_overlaps_and_none_leaves_the_page(study, assert_text_fits):
    fig = study.figure(pd.read_csv(study.CURVES_CSV), pd.read_csv(study.SUMMARY_CSV))
    assert_text_fits(fig, "leakage_optimum.png")
    study.plt.close(fig)


def test_no_label_touches_a_curve_or_a_line(study):
    """At 800 px wide, 2 px between every label in a panel and every plotted line or marker."""
    fig = study.figure(pd.read_csv(study.CURVES_CSV), pd.read_csv(study.SUMMARY_CSV))
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    gap_px = 2 * fig.bbox.width / 800
    touching = []
    for ax in fig.axes:
        for text in ax.texts:
            box = text.get_window_extent(renderer)
            for line in ax.lines:
                width_pt = line.get_markersize() if line.get_linestyle() == "None" else (
                    line.get_linewidth())
                near = box.padded(gap_px + width_pt / 2 * fig.dpi / 72)
                path = line.get_transform().transform_path(line.get_path())
                if path.intersects_bbox(near, filled=False) or any(
                        near.contains(*xy) for xy in path.vertices):
                    touching.append((text.get_text(), line.get_gid() or line.get_label()))
    study.plt.close(fig)
    assert not touching, touching
