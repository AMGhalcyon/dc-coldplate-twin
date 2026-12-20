"""Surrogate baselines (SPEC §10; decisions.md D31): splits, features, 0-D physics, metrics, the
closed-form FWS pump power, dataset loading and model files.

The fixtures solve a small Sobol sample with the Python solver, so nothing here needs the
operating dataset except the one test that checks the closed form against it.
"""

import itertools
import json

import joblib
import numpy as np
import pandas as pd
import pytest
import sklearn

from dcct.data.io import (
    HASHED_FILES,
    OFFICIAL_DIR,
    dataset_paths,
    file_sha256,
    load_dataset,
    stored_table,
)
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.plate_thermal import plate_thermal
from dcct.physics.props import PropertyRangeError, props
from dcct.physics.pump import design_heat_W, fws_operating_point, size_fws_pump
from dcct.physics.solve_rack import REQUIRED_INPUTS, solve_rack, solve_rack_batch
from dcct.surrogate.evaluate import SIGMA_LABEL, error_metrics, failed_rows_c4, false_safe
from dcct.surrogate.features import (
    FEATURE_COLUMNS,
    INPUT_COLUMNS,
    build_features,
    physics_0d,
)
from dcct.surrogate.models import (
    RidgeSurrogate,
    load_model,
    predict_all,
    save_model,
    tune_alphas,
    w_pump_fws_W,
)
from dcct.surrogate.train import (
    SPLIT_NAMES,
    fit_ridge,
    load_surrogate_config,
    make_splits,
    run_baselines,
)

# SPEC §5.4, D17: 150 kPa x 150 L/min (2.5 L/s) = 375 W of hydraulic power at V_fws_frac = 1,
# over eta_pump 0.65 x eta_motor 0.80 (V/s is fixed by the closed-form speed, so eta stays at
# eta_max). Written out by hand, not read from the model.
W_PUMP_FWS_REF_W = 375 / 0.52
REL_TOL = 1e-12


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def scfg():
    return load_surrogate_config()


@pytest.fixture(scope="module")
def sample(cfg):
    """128 solved Sobol rows in the stored-dataset layout (status, flags, feasible_ex_C3)."""
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    table = sobol_inputs(bounds, 7, DATASET_SEED)
    return stored_table(solve_rack_batch(table, cfg)).reset_index(drop=True)


def golden_inputs(cfg, **changes):
    golden = {k: v for k, v in cfg["golden_rack_inputs"].items() if not k.startswith("_")}
    return golden | changes


# ---- splits -------------------------------------------------------------------------------


def test_every_split_partitions_the_rows_and_respects_its_bounds(sample, scfg):
    splits = make_splits(sample, scfg)
    assert tuple(splits) == SPLIT_NAMES
    n = len(sample)
    for name, parts in splits.items():
        union = np.concatenate([parts["train"], parts["val"], parts["test"]])
        assert sorted(union) == list(range(n)), name
    s = splits["extrap_T_amb"]
    assert sample.T_amb.iloc[s["train"]].lt(29).all()
    assert sample.T_amb.iloc[s["val"]].between(29, 35, inclusive="left").all()
    assert sample.T_amb.iloc[s["test"]].ge(35).all()
    s = splits["extrap_u"]
    assert sample.u.iloc[s["train"]].le(0.8).all()
    assert sample.u.iloc[s["val"]].between(0.8, 0.9, inclusive="right").all()
    assert sample.u.iloc[s["test"]].gt(0.9).all()
    s = splits["topology"]
    assert sample.gpus_in_series.iloc[s["test"]].eq(2).all()
    assert sample.gpus_in_series.iloc[np.r_[s["train"], s["val"]]].eq(1).all()


def test_random_split_has_the_configured_shares_and_trains_on_the_full_ranges(sample, scfg):
    s = make_splits(sample, scfg)["random"]
    n = len(sample)
    assert abs(len(s["train"]) - 0.70 * n) <= 1 and abs(len(s["val"]) - 0.15 * n) <= 1
    train = sample.iloc[s["train"]]
    # The deployed model is trained on the whole range (D31): u > 0.9 and T_amb >= 35 included.
    assert (train.u > 0.9).any() and (train.T_amb >= 35).any()
    assert train.u.min() < 0.2 and train.T_amb.min() < -5


def test_edge_split_boundaries_belong_to_the_configured_set(scfg):
    df = pd.DataFrame({"T_amb": [28.9, 29.0, 34.9, 35.0, 36.0],
                       "u": [0.8, 0.8, 0.85, 0.9, 0.91], "gpus_in_series": 1.0})
    s = make_splits(df, scfg)
    assert list(s["extrap_T_amb"]["train"]) == [0]
    assert list(s["extrap_T_amb"]["val"]) == [1, 2]  # 29.0 goes to the upper set
    assert list(s["extrap_T_amb"]["test"]) == [3, 4]  # 35.0 goes to the test set
    assert list(s["extrap_u"]["train"]) == [0, 1]  # u = 0.8 stays in train
    assert list(s["extrap_u"]["val"]) == [2, 3]  # u = 0.9 stays in validation
    assert list(s["extrap_u"]["test"]) == [4]


def test_splits_repeat_with_the_seed_and_change_with_another(sample, scfg):
    a, b = make_splits(sample, scfg), make_splits(sample, scfg)
    c = make_splits(sample, scfg | {"seed": scfg["seed"] + 1})
    for name in ("random", "topology"):
        assert all(np.array_equal(a[name][k], b[name][k]) for k in a[name])
        assert not np.array_equal(a[name]["val"], c[name]["val"])


# ---- features and the 0-D baseline ----------------------------------------------------------


def test_features_use_only_the_inputs_and_never_room_humidity(sample, cfg):
    assert "RH_room" not in FEATURE_COLUMNS and set(INPUT_COLUMNS) <= set(REQUIRED_INPUTS)
    full = build_features(sample, cfg)
    assert list(full.columns) == list(FEATURE_COLUMNS)
    inputs_only = build_features(sample[list(INPUT_COLUMNS)], cfg)
    pd.testing.assert_frame_equal(full, inputs_only, check_exact=True)
    scrambled = sample.assign(**{c: sample[c].iloc[::-1].to_numpy()
                                 for c in ("T_j_max", "P_total_W", "RH_room")})
    pd.testing.assert_frame_equal(full, build_features(scrambled, cfg), check_exact=True)


def test_vectorised_properties_equal_the_scalar_props_at_the_estimated_inlet(cfg):
    inputs = pd.DataFrame([golden_inputs(cfg, T_fws_set=t) for t in (15.0, 32.0, 44.9)])
    got = build_features(inputs, cfg)
    V_full_m3s = lpm_to_m3s(cfg["design_flow_lpm_per_kW_full_speed"] * design_heat_W(cfg) / 1000)
    for i, T_set in enumerate(inputs.T_fws_set):
        p = props("pg25", T_set + cfg["cdu_approach_K"])
        mcp = p["rho"] * inputs.s_tcs[i] * V_full_m3s * p["cp"]
        assert got.mcp_est_WK[i] == pytest.approx(mcp, rel=1e-12)
        assert got.dT_cal_est_K[i] == pytest.approx(design_heat_W(cfg) * inputs.u[i] / mcp,
                                                    rel=1e-12)
        assert got.T_fws_minus_amb_K[i] == pytest.approx(T_set - inputs.T_amb[i])


def test_features_refuse_a_temperature_outside_the_property_table(cfg):
    with pytest.raises(PropertyRangeError, match="outside the pg25 table"):
        build_features(pd.DataFrame([golden_inputs(cfg, T_fws_set=79.0)]), cfg)  # 79 + 3 K > 80


def test_estimated_reynolds_number_is_laminar_and_rises_with_a_second_gpu_in_series(cfg):
    inputs = pd.DataFrame([golden_inputs(cfg, gpus_in_series=1.0),
                           golden_inputs(cfg, gpus_in_series=2.0)])
    Re = build_features(inputs, cfg).Re_est
    assert 20 < Re[0] < 500
    assert Re[1] > Re[0]  # fewer parallel branches, so more flow per plate


def test_physics_0d_at_the_golden_point_matches_a_hand_calculation(cfg, scfg):
    inputs = pd.DataFrame([golden_inputs(cfg)])
    got = physics_0d(inputs, cfg, scfg).iloc[0]
    T_sup_C = 32.0 + cfg["cdu_approach_K"]
    R_total_KW = plate_thermal(cfg["plate"], props("pg25", cfg["cdu"]["T_props_tcs_C"]),
                               lpm_to_m3s(scfg["design_plate_flow_lpm"]))["R_total_KW"]
    assert got.T_tcs_sup == pytest.approx(T_sup_C, abs=1e-12)
    assert got.T_j_max == pytest.approx(T_sup_C + cfg["gpu_tdp_W"] * R_total_KW, rel=1e-12)
    assert got.P_IT_W == pytest.approx(design_heat_W(cfg), rel=1e-12)  # u = 1: the design heat
    mcp = build_features(inputs, cfg).mcp_est_WK[0]
    assert got.T_tcs_ret == pytest.approx(T_sup_C + design_heat_W(cfg) / mcp, rel=1e-12)


def test_physics_0d_rises_with_load_and_set_point_and_ignores_the_topology(cfg, scfg):
    base = golden_inputs(cfg, u=0.5)
    inputs = pd.DataFrame([base, base | {"u": 0.9}, base | {"T_fws_set": 40.0},
                           base | {"gpus_in_series": 2.0}])
    t = physics_0d(inputs, cfg, scfg).T_j_max
    assert t[1] > t[0] and t[2] > t[0] and t[3] == t[0]


# ---- metrics --------------------------------------------------------------------------------


def test_error_metrics_match_a_hand_calculation():
    got = error_metrics(np.array([1.0, 2.0, 3.0, 4.0]), np.array([1.0, 3.0, 3.0, 2.0]))
    assert got["MAE"] == 0.75 and got["max_abs"] == 2.0 and got["n"] == 4
    assert got["P99"] == pytest.approx(np.percentile([0, 1, 0, 2], 99))


def test_false_safe_counts_match_a_hand_table_with_the_margin_and_the_band():
    # limit 90, z*sigma = 1.645 * 1.0; the predicted-safe rows are 0, 1, 2 and 4
    c1 = np.array([0, 1, 0, 1, 1, 0, np.nan])
    true = np.array([85.0, 91.0, 89.5, 95.0, 92.0, 88.0, np.nan])
    pred = np.array([80.0, 80.0, 88.0, 94.0, 87.0, 90.0, 70.0])
    got = false_safe(c1, true, pred, sigma_K=1.0, z=1.645, T_j_lim_C=90.0, band_K=2.0)
    assert (got["n_rows"], got["n_excluded"]) == (6, 1)
    assert (got["n_pred_safe"], got["n_false_safe"], got["n_unsafe"]) == (4, 2, 3)
    assert got["rate_of_pred_safe"] == pytest.approx(2 / 4)
    assert got["rate_of_all"] == pytest.approx(2 / 6)
    assert got["rate_of_unsafe"] == pytest.approx(2 / 3)
    # band |true - 90| <= 2: rows 1, 2, 4, 5; predicted safe among them: 1, 2, 4
    assert (got["band_n_rows"], got["band_n_pred_safe"], got["band_n_false_safe"]) == (4, 3, 2)
    assert got["band_rate_of_pred_safe"] == pytest.approx(2 / 3)
    assert got["band_rate_of_unsafe"] == pytest.approx(1.0)


def test_false_safe_rate_is_nan_when_nothing_is_predicted_safe():
    got = false_safe(np.array([0.0, 1.0]), np.array([80.0, 95.0]), np.array([100.0, 100.0]),
                     sigma_K=1.0, z=1.645, T_j_lim_C=90.0, band_K=2.0)
    assert got["n_pred_safe"] == 0 and np.isnan(got["rate_of_pred_safe"])
    assert got["n_false_safe"] == 0


def test_failed_rows_c4_counts_the_failed_rows_the_rule_does_not_flag():
    status = np.array(["ok", "out_of_property_range", "out_of_property_range",
                       "out_of_property_range", "runaway"])
    # C4 is T > limit: 65.0 is not flagged; the ok and runaway rows are not counted
    got = failed_rows_c4(status, np.array([50.0, 70.0, 65.0, 60.0, 50.0]), 65.0)
    assert (got["n_rows"], got["n_flagged"], got["n_false_safe"]) == (3, 1, 2)
    assert got["rate_of_rows"] == pytest.approx(2 / 3)
    assert np.isnan(failed_rows_c4(status[:1], np.array([50.0]), 65.0)["rate_of_rows"])


def test_the_c4_rule_flags_every_out_of_property_range_row_of_the_dataset(cfg, scfg):
    parquet, _ = dataset_paths(1, OFFICIAL_DIR)
    if not parquet.exists():
        pytest.skip(f"{parquet} is not in the repository; run generate_dataset.py")
    df = pd.read_parquet(parquet).reset_index(drop=True)
    failed = df[df.status == "out_of_property_range"]
    assert len(failed) > 0 and (failed.C4 == 1).all()  # infeasible ground truth: C4 by construction
    split = make_splits(df, scfg)["random"]
    model, _ = fit_ridge(build_features(df, cfg), df, split, scfg)
    limit_C = cfg["constraints"]["T_tcs_ret_max_C"]
    got = failed_rows_c4(failed.status, predict_all(model, failed, cfg).T_tcs_ret, limit_C)
    print(f"C4 rule on the predicted T_tcs_ret: {got['n_flagged']} of {got['n_rows']} failed rows "
          f"flagged, {got['n_false_safe']} false-safe")
    assert got["n_false_safe"] == 0


# ---- no runaway in the sampling box (D31) ----------------------------------------------------


def test_runaway_cannot_occur_in_the_sampling_box_at_the_default_leakage_parameters(cfg):
    leak = cfg["leakage"]
    assert (leak["beta_perK"], leak["f_leak"], leak["T_ref_C"]) == (0.012, 0.15, 85)
    box = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    # worst corner for leakage: hot coolant, high load, poor TIM, fouled CDU, low FWS flow
    worst = {"u": box["u"]["max"], "RH_room": box["RH_room"]["max"],
             "T_fws_set": box["T_fws_set"]["max"], "V_fws_frac": box["V_fws_frac"]["min"],
             "R_tim_Kcm2W": box["R_tim_Kcm2W"]["max"], "phi_UA": box["phi_UA"]["min"]}
    kappa = []
    for n_gpu, s_tcs, T_amb in itertools.product(
            box["gpus_in_series"]["values"], (box["s_tcs"]["min"], 0.5, 0.7, box["s_tcs"]["max"]),
            (box["T_amb"]["min"], box["T_amb"]["max"])):
        inputs = worst | {"gpus_in_series": n_gpu, "s_tcs": s_tcs, "T_amb": T_amb}
        try:
            kappa.append(solve_rack(inputs, cfg)["kappa_max"])
        except PropertyRangeError:
            pass  # coolant above 80 degC, before any runaway; ThermalRunawayError would fail here
    print(f"worst corner: {len(kappa)} of 16 solve, largest kappa {max(kappa):.3f}")
    assert kappa and max(kappa) < 0.5


# ---- the closed-form FWS pump power (D31) ----------------------------------------------------


@pytest.mark.parametrize("V_frac", [0.4, 0.7, 1.0, 1.2])
def test_fws_pump_power_is_the_reference_times_the_flow_fraction_cubed(cfg, V_frac):
    expected_W = W_PUMP_FWS_REF_W * V_frac**3
    op = fws_operating_point(V_frac * lpm_to_m3s(cfg["v_fws_design_lpm"]), size_fws_pump(cfg), cfg)
    assert op["W_pump_W"] == pytest.approx(expected_W, rel=REL_TOL)
    assert w_pump_fws_W(np.array([V_frac]), cfg)[0] == pytest.approx(expected_W, rel=REL_TOL)
    solved = solve_rack(golden_inputs(cfg, V_fws_frac=V_frac), cfg)
    assert solved["W_pump_fws_W"] == pytest.approx(expected_W, rel=REL_TOL)


def test_fws_pump_power_closed_form_on_the_dataset():
    parquet, _ = dataset_paths(1, OFFICIAL_DIR)
    if not parquet.exists():
        pytest.skip(f"{parquet} is not in the repository; run generate_dataset.py")
    df = pd.read_parquet(parquet)
    df = df[df.status == "ok"]
    rel = (df.W_pump_fws_W / (W_PUMP_FWS_REF_W * df.V_fws_frac**3) - 1).abs()
    print(f"W_pump_fws = {W_PUMP_FWS_REF_W:.6f} W x V_fws_frac^3 on {len(df)} rows: "
          f"max relative error {rel.max():.2e}")
    assert rel.max() < REL_TOL


# ---- fitting --------------------------------------------------------------------------------


def test_failed_rows_are_not_used_for_fitting(sample, cfg, scfg):
    failed = sample.iloc[[0]].copy()
    failed[list(scfg["targets"]) + ["P_total_W", "C1"]] = np.nan
    failed["status"] = "out_of_property_range"
    df = pd.concat([sample, failed], ignore_index=True)
    split = make_splits(df, scfg)["random"]
    split["train"] = np.append(split["train"], len(df) - 1)
    model, sigma = fit_ridge(build_features(df, cfg), df, split, scfg)
    assert np.isfinite(sigma)
    assert np.isfinite(model.predict(build_features(sample, cfg)).to_numpy()).all()


def test_changing_the_test_rows_changes_neither_the_alphas_nor_the_fitted_model(sample, cfg, scfg):
    split = make_splits(sample, scfg)["random"]
    feats = build_features(sample, cfg)
    changed = sample.copy()
    for c in scfg["targets"]:
        changed.loc[changed.index[split["test"]], c] *= 3.0
    a, sigma_a = fit_ridge(feats, sample, split, scfg)
    b, sigma_b = fit_ridge(feats, changed, split, scfg)
    assert a.alphas == b.alphas and sigma_a == sigma_b
    pd.testing.assert_frame_equal(a.predict(feats), b.predict(feats), check_exact=True)


def test_alpha_is_chosen_from_the_grid_per_target(sample, cfg, scfg):
    split = make_splits(sample, scfg)["random"]
    feats, ok = build_features(sample, cfg), (sample.status == "ok").to_numpy()
    tr, va = split["train"][ok[split["train"]]], split["val"][ok[split["val"]]]
    got = tune_alphas(feats.iloc[tr], sample.iloc[tr], feats.iloc[va], sample.iloc[va],
                      scfg["alphas"], scfg["targets"])
    assert set(got) == set(scfg["targets"]) and set(got.values()) <= set(scfg["alphas"])


def test_predict_all_adds_the_closed_form_pump_and_a_consistent_total(sample, cfg, scfg):
    split = make_splits(sample, scfg)["random"]
    model, _ = fit_ridge(build_features(sample, cfg), sample, split, scfg)
    pred = predict_all(model, sample, cfg)
    ok = sample.status == "ok"
    np.testing.assert_allclose(pred.W_pump_fws_W[ok], sample.W_pump_fws_W[ok], rtol=1e-10)
    parts = ["P_IT_W", "W_pump_tcs_W", "W_pump_fws_W", "W_fan_W", "W_chiller_W"]
    np.testing.assert_allclose(pred.P_total_W, pred[parts].sum(axis=1), rtol=1e-12)


def test_run_baselines_reports_every_split_for_both_models(sample, cfg, scfg):
    metrics, preds = run_baselines(sample, cfg, scfg)
    assert set(metrics.split) == set(SPLIT_NAMES) and set(metrics.model) == {"physics_0d", "ridge"}
    assert set(preds) == {(s, m) for s in SPLIT_NAMES for m in ("physics_0d", "ridge")}
    ridge = metrics[(metrics.model == "ridge") & (metrics.split == "random")]
    assert {"T_j_max", "P_total_W", "W_chiller_W", "C1"} <= set(ridge.quantity)
    zero_d = metrics[metrics.model == "physics_0d"]
    assert "P_total_W" not in set(zero_d.quantity) and "W_chiller_W" not in set(zero_d.quantity)
    assert set(zero_d.quantity) >= {"T_j_max", "T_tcs_sup", "T_tcs_ret", "P_IT_W", "C1"}
    chiller = ridge[ridge.quantity == "W_chiller_W"].set_index("metric").value
    assert {"MAPE_positive", "WAPE"} <= set(chiller.index)
    assert "C4_failed_rows" in set(metrics.quantity)
    c1_rows = metrics.quantity == "C1"  # every false-safe figure names its sigma (D31)
    assert (metrics.note[c1_rows] == SIGMA_LABEL).all() and (metrics.note[~c1_rows] == "").all()
    again, _ = run_baselines(sample, cfg, scfg)
    pd.testing.assert_frame_equal(metrics, again, check_exact=True)


# ---- dataset loading ------------------------------------------------------------------------


def write_fake_dataset(tmp_path, **sidecar_changes):
    """A 3-row dataset with a valid sidecar, then ``sidecar_changes`` applied to the sidecar."""
    parquet, sidecar = dataset_paths(7, tmp_path)
    pd.DataFrame({"u": np.arange(3, dtype=float)}).to_parquet(parquet, index=False)
    meta = {"version": 7, "rows": 3, "changed_during_run": False,
            "provenance": {"git_commit": "abc", "git_dirty": False,
                           "sha256": {p.name: file_sha256(p) for p in HASHED_FILES}}}
    sidecar.write_text(json.dumps(meta | sidecar_changes))
    return meta


def test_load_dataset_returns_the_table_and_its_sidecar(tmp_path):
    meta = write_fake_dataset(tmp_path)
    df, got = load_dataset(7, tmp_path)
    assert len(df) == 3 and got == meta


@pytest.mark.parametrize("change, message", [
    ({"rows": 4}, "rows"),
    ({"changed_during_run": True}, "changed during"),
    ({"provenance": {"git_commit": "abc", "git_dirty": True, "sha256": {}}}, "uncommitted"),
    ({"provenance": {"git_commit": "abc", "git_dirty": False,
                     "sha256": {"reference_rack.json": "0" * 64}}}, "reference_rack.json"),
])
def test_load_dataset_refuses_a_dataset_that_cannot_be_trusted(tmp_path, change, message):
    write_fake_dataset(tmp_path, **change)
    with pytest.raises(ValueError, match=message):
        load_dataset(7, tmp_path)


# ---- model files ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def fitted(sample, cfg, scfg):
    split = make_splits(sample, scfg)["random"]
    return fit_ridge(build_features(sample, cfg), sample, split, scfg)


def test_a_saved_model_predicts_identically_after_loading(fitted, sample, cfg, tmp_path):
    model, sigma = fitted
    path = tmp_path / "ridge.joblib"
    save_model(model, path, {"split": "random", "sigma_T_j_K": sigma})
    side = json.loads(path.with_suffix(".json").read_text())
    assert side["versions"]["scikit-learn"] == sklearn.__version__
    assert side["split"] == "random" and side["features"] == list(FEATURE_COLUMNS)
    loaded = load_model(path)
    assert isinstance(loaded, RidgeSurrogate)
    feats = build_features(sample, cfg)
    pd.testing.assert_frame_equal(loaded.predict(feats), model.predict(feats), check_exact=True)


def test_loading_a_model_refuses_another_scikit_learn_version(fitted, tmp_path):
    model, _ = fitted
    path = tmp_path / "ridge.joblib"
    save_model(model, path, {})
    side = json.loads(path.with_suffix(".json").read_text())
    side["versions"]["scikit-learn"] = "0.0.0"
    path.with_suffix(".json").write_text(json.dumps(side))
    with pytest.raises(RuntimeError, match="scikit-learn 0.0.0"):
        load_model(path)


def test_loading_a_model_without_its_sidecar_fails(fitted, tmp_path):
    model, _ = fitted
    joblib.dump(model, tmp_path / "bare.joblib")
    with pytest.raises(FileNotFoundError):
        load_model(tmp_path / "bare.joblib")
