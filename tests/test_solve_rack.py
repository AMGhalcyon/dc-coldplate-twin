"""solve_rack / solve_rack_batch (SPEC §6, §5.5–5.8; decisions.md D20): golden rack case,
input validation, batch statuses, V5 (energy closure) and V9 (solver-tolerance independence)."""

import copy
import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import qmc

from dcct.physics.compare import scaled_errors
from dcct.physics.config import load_config
from dcct.physics.leakage import ThermalRunawayError
from dcct.physics.props import PropertyRangeError
from dcct.physics.solve_rack import (
    BATCH_COLUMNS,
    FLAGS,
    ConvergenceError,
    solve_rack,
    solve_rack_batch,
)

# SPEC §9 sampling ranges (gpus_in_series drawn from {1, 2}).
RANGES = {"u": (0.1, 1.0), "T_amb": (-10.0, 45.0), "RH_room": (0.2, 0.7),
          "T_fws_set": (15.0, 45.0), "s_tcs": (0.3, 1.0), "V_fws_frac": (0.4, 1.2),
          "R_tim_Kcm2W": (0.01, 0.10), "phi_UA": (0.7, 1.0)}
SEED = 20261210
V5_REL = 1e-6   # SPEC V5: |residual| < 1e-6·Q
V9_REL = 1e-6   # SPEC V9: |Δx| <= 1e-6·scale_x under 100× tighter tolerances (D20 item 15)
# Hot corner that leaves the PG25 table on an outer-loop iterate (D20; found by probing).
OUT_OF_RANGE = {"T_fws_set": 40.0, "s_tcs": 0.3, "gpus_in_series": 2, "R_tim_Kcm2W": 0.1,
                "phi_UA": 0.7, "V_fws_frac": 0.4, "T_amb": 45.0}
RUNAWAY = {"R_tim_Kcm2W": 1.0}  # κ ≥ 1 at the GPU with the default leakage block (§5.3)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def golden(cfg):
    return cfg["golden_rack_inputs"]


@pytest.fixture(scope="module")
def golden_out(cfg, golden):
    return solve_rack(golden, cfg)


def sobol_table(n: int) -> pd.DataFrame:
    x = qmc.Sobol(d=len(RANGES) + 1, scramble=True, seed=SEED).random(n)
    df = pd.DataFrame({k: lo + x[:, i] * (hi - lo)
                       for i, (k, (lo, hi)) in enumerate(RANGES.items())})
    df["gpus_in_series"] = np.where(x[:, -1] < 0.5, 1, 2)
    return df


def assert_v5(out: dict) -> None:
    worst = max(out["energy_residuals_W"].values())
    assert worst < V5_REL * out["P_IT_W"], out["energy_residuals_W"]


# --- golden rack case -------------------------------------------------------------------------

def test_golden_converges_and_closes_energy(golden_out):
    assert golden_out["converged"]
    assert golden_out["iterations"] == len(golden_out["residual_history_K"])
    assert golden_out["residual_history_K"][-1] < 1e-6
    assert_v5(golden_out)


def test_golden_is_near_design_point(golden_out):
    # Sanity, not pins: 3 K CDU approach at design (Appendix A), ~180 L/min, feasible.
    assert golden_out["T_tcs_sup"] == pytest.approx(35.0, abs=0.2)
    assert golden_out["V_tcs_lpm"] == pytest.approx(180.0, rel=0.01)
    assert golden_out["T_tcs_ret"] > golden_out["T_tcs_sup"]
    assert golden_out["T_fws_sup"] == 32.0
    assert golden_out["feasible"] and golden_out["all_laminar"]
    assert golden_out["P_total_W"] == pytest.approx(golden_out["P_IT_W"] + golden_out["P_cool_W"])
    assert golden_out["pPUE_cool"] > 1.0


def test_golden_powers_sum(golden_out):
    o = golden_out
    assert o["P_cool_W"] == pytest.approx(o["W_pump_tcs_W"] + o["W_pump_fws_W"] + o["W_fan_W"]
                                          + o["W_chiller_W"], rel=1e-14)


def test_cfg_not_mutated(cfg, golden):
    before = copy.deepcopy(cfg)
    solve_rack(golden | {"R_tim_Kcm2W": 0.08, "phi_UA": 0.7, "gpus_in_series": 2}, cfg)
    assert cfg == before


def test_topology_two_in_series(cfg, golden):
    out = solve_rack(golden | {"gpus_in_series": 2}, cfg)
    assert len(out["T_j_C"]) == 2 and out["converged"]
    assert_v5(out)


def test_w_class_input_overrides_config(cfg, golden):
    assert solve_rack(golden | {"w_class": "W17"}, cfg)["C3"]
    assert not solve_rack(golden | {"w_class": "W45"}, cfg)["C3"]


# --- input validation --------------------------------------------------------------------------

@pytest.mark.parametrize("s_tcs", [0.29, 1.01])
def test_s_tcs_outside_c7_raises(cfg, golden, s_tcs):
    with pytest.raises(ValueError, match="outside C7"):
        solve_rack(golden | {"s_tcs": s_tcs}, cfg)


def test_missing_input_raises(cfg, golden):
    with pytest.raises(ValueError, match="missing"):
        solve_rack({k: v for k, v in golden.items() if k != "T_amb"}, cfg)


def test_non_finite_input_raises(cfg, golden):
    with pytest.raises(ValueError, match="non-finite"):
        solve_rack(golden | {"u": math.nan}, cfg)


@pytest.mark.parametrize("bad", [{"u": -0.1}, {"u": 1.1}, {"V_fws_frac": 0.0}, {"RH_room": 0.0},
                                 {"RH_room": 1.2}])
def test_bad_u_fws_flow_or_rh_raises(cfg, golden, bad):
    with pytest.raises(ValueError, match="need 0 <= u <= 1"):
        solve_rack(golden | bad, cfg)


@pytest.mark.parametrize("n_s", [0, 1.9999999, 2.5])
def test_gpus_in_series_must_be_whole(cfg, golden, n_s):
    # Code review M2: was silently truncated by int() in Python, rejected later in MATLAB.
    with pytest.raises(ValueError, match="whole number"):
        solve_rack(golden | {"gpus_in_series": n_s}, cfg)


def test_unknown_w_class_raises_before_the_solve(cfg, golden):
    with pytest.raises(ValueError, match="w_class"):
        solve_rack(golden | {"w_class": "W99"}, cfg)


@pytest.mark.parametrize("T_fws_set", [12.0, 30.0])
def test_zero_utilisation_solves(cfg, golden, T_fws_set):
    # Code review M1: zero-heat CPU plates gave few-ulp cp_mean spans and a division by zero.
    out = solve_rack(golden | {"u": 0.0, "T_fws_set": T_fws_set, "T_amb": 20.0}, cfg)
    assert out["converged"] and out["T_j_max"] > T_fws_set
    assert_v5(out)


def test_not_converged_carries_history(cfg, golden):
    c = copy.deepcopy(cfg)
    c["solver"]["max_iter"] = 2
    with pytest.raises(ConvergenceError) as err:
        solve_rack(golden, c)
    assert len(err.value.history) == 2


# --- batch -------------------------------------------------------------------------------------

def test_batch_statuses(cfg, golden):
    rows = [golden, golden | OUT_OF_RANGE, golden | RUNAWAY]
    out = solve_rack_batch(pd.DataFrame(rows), cfg)
    assert list(out["status"]) == ["ok", "out_of_property_range", "runaway"]
    assert list(out["converged"]) == [True, False, False]
    ok, oor, run = (out.iloc[i] for i in range(3))
    assert ok["feasible"] == 1.0 and ok["T_j_max"] > 0
    assert oor["C4"] == 1.0 and oor["feasible"] == 0.0 and math.isnan(oor["T_j_max"])
    assert run["C1"] == 1.0 and run["feasible"] == 0.0 and math.isnan(run["P_IT_W"])
    assert all(math.isnan(oor[f]) for f in FLAGS if f != "C4")
    assert out.attrs["status_summary"]["out_of_property_range"] == {"count": 1, "share": 1 / 3}


def test_batch_not_converged_row(cfg, golden):
    c = copy.deepcopy(cfg)
    c["solver"]["max_iter"] = 2
    row = solve_rack_batch(pd.DataFrame([golden]), c).iloc[0]
    assert row["status"] == "not_converged" and not row["converged"]
    assert all(math.isnan(row[f]) for f in (*FLAGS, "feasible"))


def test_batch_ok_row_matches_solve_rack(cfg, golden, golden_out):
    row = solve_rack_batch(pd.DataFrame([golden]), cfg).iloc[0]
    for k in BATCH_COLUMNS:
        assert row[k] == golden_out[k], k


def test_batch_propagates_other_errors(cfg, golden):
    with pytest.raises(ValueError, match="outside C7"):
        solve_rack_batch(pd.DataFrame([golden | {"s_tcs": 0.1}]), cfg)


# --- V5 energy closure and V9 tolerance independence -------------------------------------------

@pytest.mark.parametrize("T_fws_set", [15.0, 45.0])
def test_v5_at_low_load_high_flow_corner(cfg, golden, T_fws_set):
    # Code review L2: residual ~ C_tcs·tol_K, largest relative to Q at u = 0.1, s_tcs = 1.
    assert_v5(solve_rack(golden | {"u": 0.1, "s_tcs": 1.0, "T_fws_set": T_fws_set,
                                   "V_fws_frac": 1.2}, cfg))


@pytest.mark.slow
def test_v5_at_all_corners_of_the_sampling_box(cfg):
    # Code review L2: all 2^9 corners of the SPEC §9 box; out-of-table corners are D20 item 3.
    import itertools

    keys = (*RANGES, "gpus_in_series")
    for corner in itertools.product(*RANGES.values(), (1, 2)):
        try:
            assert_v5(solve_rack(dict(zip(keys, corner, strict=True)), cfg))
        except PropertyRangeError:
            continue


def _v5_sweep(cfg: dict, n: int) -> None:
    out = solve_rack_batch(sobol_table(n), cfg)
    ok = out[out["status"] == "ok"]
    assert len(ok) > 0.8 * n
    for _, r in ok.iterrows():
        assert_v5(solve_rack({k: r[k] for k in (*RANGES, "gpus_in_series")}, cfg))


def test_v5_energy_closure_sobol_64(cfg):
    _v5_sweep(cfg, 64)


@pytest.mark.slow
def test_v5_energy_closure_sobol_1024(cfg):
    _v5_sweep(cfg, 1024)


def _tight(cfg: dict) -> dict:
    t = copy.deepcopy(cfg)
    for block, key in (("solver", "tol_K"), ("leakage", "tol_K"), ("hydraulics", "tol_m3s"),
                       ("drycooler", "tol_dimless"), ("drycooler", "tol_K")):
        t[block][key] /= 100
    return t


def test_d22_p_cool_is_continuous_at_the_golden_partial_chiller_switch(cfg):
    # D22: the fans stop where they stop paying for themselves, not at T_amb = T_dc,in.
    lo, hi = 38.0, 43.0
    for _ in range(45):
        mid = (lo + hi) / 2
        if solve_rack(cfg["golden_rack_inputs"] | {"T_amb": mid}, cfg)["mode"] == "partial":
            lo = mid
        else:
            hi = mid
    a = solve_rack(cfg["golden_rack_inputs"] | {"T_amb": lo}, cfg)
    b = solve_rack(cfg["golden_rack_inputs"] | {"T_amb": hi}, cfg)
    assert (a["mode"], b["mode"]) == ("partial", "chiller")
    assert lo == pytest.approx(40.69, abs=0.01)
    assert b["T_dc_in_C"] > hi + 2  # well before the old switch at T_amb = T_dc,in
    assert a["P_cool_W"] == pytest.approx(b["P_cool_W"], abs=0.05)  # the ≈3 kW step is gone


V9_BOUNDARY = {"T_amb": 24.97}  # near the free/partial boundary: W_chiller_W ≈ 5.7 W (D20)


def test_v9_tolerance_independence(cfg, golden):
    # Scaled criterion (owner, D20 item 15): |Δx| <= 1e-6·scale_x; tolerances are not changed.
    tight = _tight(cfg)
    names = [k for k in BATCH_COLUMNS if k != "iterations"]
    table = pd.concat([pd.DataFrame([golden, golden | V9_BOUNDARY]), sobol_table(16)],
                      ignore_index=True)
    checked = 0
    for _, r in table.iterrows():
        inp = {k: r[k] for k in (*RANGES, "gpus_in_series")}
        try:
            a = solve_rack(inp, cfg)
        except (ValueError, ThermalRunawayError):
            continue
        b = solve_rack(inp, tight)
        assert a["mode"] == b["mode"]
        err = scaled_errors(a, b, names)
        assert max(err.values()) <= V9_REL, {k: v for k, v in err.items() if v > V9_REL}
        checked += 1
    assert checked >= 12
