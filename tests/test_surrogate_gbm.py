"""Gradient-boosted surrogate (SPEC §10 model 2; decisions.md D32): monotone T_j_max, mode
classifier, W_chiller hurdle in two variants.

The fixtures solve a small Sobol sample with the Python solver; only the identity check on the
operating dataset needs it (and is skipped where it is absent).
"""

import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.data.io import OFFICIAL_DIR, dataset_paths, stored_table
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.chiller import chiller
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import REQUIRED_INPUTS, solve_rack, solve_rack_batch
from dcct.surrogate.evaluate import (
    SIGMA_LABEL,
    error_metrics,
    evaluate_predictions,
    mode_accuracy,
)
from dcct.surrogate.features import ENGINEERED_COLUMNS, INPUT_COLUMNS, build_features
from dcct.surrogate.gbm import (
    CHILLER_FORMS,
    MONOTONE,
    T_J_FEATURES,
    check_chiller_variant,
    chiller_cop,
    chiller_power_log,
    chiller_power_per_mode,
    evaluate_gbm,
    fit_gbm,
    monotonicity_sweeps,
)
from dcct.surrogate.models import predict_all
from dcct.surrogate.train import SPLIT_NAMES, load_surrogate_config, make_splits


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def scfg():
    """The real config with a small tree cap, so the fits take seconds."""
    real = load_surrogate_config()
    return real | {"gbm": real["gbm"] | {"max_iter": 80}}


@pytest.fixture(scope="module")
def bounds():
    return load_config(REPO_ROOT / "config" / "sampling_bounds.json")


@pytest.fixture(scope="module")
def sample(cfg, bounds):
    table = sobol_inputs(bounds, 9, DATASET_SEED)
    return stored_table(solve_rack_batch(table, cfg)).reset_index(drop=True)


@pytest.fixture(scope="module")
def split(sample, scfg):
    return make_splits(sample, scfg)["random"]


@pytest.fixture(scope="module")
def fitted(sample, split, cfg, scfg):
    """(refit model, train-only probe, {"gbm": sigma, "gbm_free": sigma})."""
    return fit_gbm(build_features(sample, cfg), sample, split, cfg, scfg)


# ---- the monotone junction temperature ------------------------------------------------------


def test_t_j_uses_the_seven_raw_inputs_and_the_four_monotone_signs():
    assert set(T_J_FEATURES) == set(INPUT_COLUMNS) - {"T_amb"}
    assert not set(T_J_FEATURES) & set(ENGINEERED_COLUMNS)
    assert MONOTONE == {"u": 1, "T_fws_set": 1, "R_tim_Kcm2W": 1, "V_fws_frac": -1}


def test_the_constrained_t_j_never_violates_a_sign_in_one_dimensional_sweeps(fitted, bounds):
    model = fitted[0]
    got = monotonicity_sweeps(model.predict_t_j, bounds, per_input=250, points=25, seed=1)
    assert list(got.input) == list(MONOTONE)
    assert (got.n_sweeps == 250).all()
    assert (got.violation_rate == 0).all() and (got.max_violation <= 1e-9).all()


def test_the_sweeps_catch_a_model_that_goes_the_wrong_way(bounds):
    got = monotonicity_sweeps(lambda x: -x["u"].to_numpy(), bounds, per_input=20, points=5, seed=1)
    u = got.set_index("input").loc["u"]
    assert u.violation_rate == 1.0 and u.max_violation > 0


# ---- the two chiller hurdle variants --------------------------------------------------------


def test_log_hurdle_is_the_on_probability_times_the_exponential_or_a_hard_gate():
    p_on, log_W = np.array([0.0, 0.4, 0.6, 1.0]), np.log([100.0, 200.0, 300.0, 400.0])
    np.testing.assert_allclose(chiller_power_log(p_on, log_W, hard=False), [0, 80, 180, 400])
    np.testing.assert_allclose(chiller_power_log(p_on, log_W, hard=True), [0, 0, 300, 400])


def test_per_mode_hurdle_weights_the_clipped_trim_duties_and_divides_by_the_cop():
    proba = pd.DataFrame({"free": [1.0, 0.2, 0.5], "partial": [0.0, 0.5, 0.3],
                          "chiller": [0.0, 0.3, 0.2]})
    Q_partial = np.array([1000.0, 1000.0, -500.0])  # a negative duty is clipped to 0
    Q_chiller = np.array([2000.0, 2000.0, 4000.0])
    COP = np.array([4.0, 5.0, 2.0])
    got = chiller_power_per_mode(proba, Q_partial, Q_chiller, COP, hard=False)
    np.testing.assert_allclose(got, [0, (500 + 600) / 5, 800 / 2])
    hard = chiller_power_per_mode(proba, Q_partial, Q_chiller, COP, hard=True)  # most likely mode
    np.testing.assert_allclose(hard, [0, 1000 / 5, 0])


def test_trim_duty_over_the_cop_gives_back_the_chiller_power_also_with_a_clipped_lift(cfg):
    T_set, T_amb = np.array([18.0, 45.0]), np.array([35.0, -10.0])
    COP = chiller_cop(T_set, T_amb, cfg)
    for i, clipped in enumerate((False, True)):
        direct = chiller(5000.0, T_set[i], T_amb[i], cfg)
        assert direct["lift_clipped"] is clipped
        assert 5000.0 / COP[i] == pytest.approx(direct["W_chiller_W"], rel=1e-12)


def test_the_cop_of_the_trim_target_is_the_one_the_solver_used(sample, cfg):
    rows = sample[(sample.status == "ok") & (sample["mode"] != "free")].head(5)
    COP = chiller_cop(rows.T_fws_set, rows.T_amb, cfg)
    for (_, row), cop_row in zip(rows.iterrows(), COP, strict=True):
        solved = solve_rack({k: row[k] for k in REQUIRED_INPUTS}, cfg)
        assert cop_row == pytest.approx(solved["COP"], rel=1e-12)
        assert row.W_chiller_W * cop_row == pytest.approx(solved["Q_trim_W"], rel=1e-9)


def test_stored_chiller_power_is_positive_exactly_outside_free_mode(sample):
    ok = sample[sample.status == "ok"]
    assert ((ok["mode"] == "free") == (ok.W_chiller_W == 0)).all()


def test_stored_chiller_power_identity_holds_on_the_dataset():
    parquet, _ = dataset_paths(1, OFFICIAL_DIR)
    if not parquet.exists():
        pytest.skip(f"{parquet} is not in the repository; run generate_dataset.py")
    df = pd.read_parquet(parquet, columns=["status", "mode", "W_chiller_W"])
    ok = df[df.status == "ok"]
    assert ((ok["mode"] == "free") == (ok.W_chiller_W == 0)).all()


def test_predictions_have_every_target_a_non_negative_chiller_and_a_total(fitted, sample, cfg,
                                                                          scfg):
    model = fitted[0]
    pred = predict_all(model, sample, cfg)
    assert set(scfg["targets"]) <= set(pred.columns)
    forms = model.chiller_forms(build_features(sample, cfg))
    assert tuple(forms) == CHILLER_FORMS
    assert all((w >= 0).all() and np.isfinite(w).all() for w in forms.values())
    chosen = forms[f"{scfg['chiller_variant']}_expected"]
    np.testing.assert_array_equal(pred.W_chiller_W, chosen)
    parts = ["P_IT_W", "W_pump_tcs_W", "W_pump_fws_W", "W_fan_W", "W_chiller_W"]
    np.testing.assert_allclose(pred.P_total_W, pred[parts].sum(axis=1), rtol=1e-12)


# ---- fitting: no leakage, no failed rows, repeatable ----------------------------------------


def test_changing_the_test_rows_changes_neither_sigma_nor_any_prediction(fitted, sample, split,
                                                                         cfg, scfg):
    feats = build_features(sample, cfg)
    changed = sample.copy()
    for c in scfg["targets"]:
        changed.loc[changed.index[split["test"]], c] *= 3.0
    changed.loc[changed.index[split["test"]], "mode"] = "chiller"
    model, _, sigma = fit_gbm(feats, changed, split, cfg, scfg)
    assert sigma == fitted[2]
    pd.testing.assert_frame_equal(model.predict(feats), fitted[0].predict(feats), check_exact=True)


def test_failed_rows_are_not_used_for_fitting(fitted, sample, split, cfg, scfg):
    failed = sample.iloc[[0]].copy()
    failed[list(scfg["targets"]) + ["P_total_W", "C1"]] = np.nan
    failed["status"], failed["mode"] = "out_of_property_range", None
    df = pd.concat([sample, failed], ignore_index=True)
    with_failed = split | {"train": np.append(split["train"], len(df) - 1)}
    model, _, sigma = fit_gbm(build_features(df, cfg), df, with_failed, cfg, scfg)
    assert sigma == fitted[2]
    feats = build_features(sample, cfg)
    pd.testing.assert_frame_equal(model.predict(feats), fitted[0].predict(feats), check_exact=True)


# ---- metrics and the variant guard ----------------------------------------------------------


def test_mode_accuracy_scores_on_off_from_the_probability_and_three_classes_from_the_label():
    true = np.array(["free", "partial", "chiller", "partial"])
    pred = np.array(["free", "chiller", "chiller", "free"])
    got = mode_accuracy(true, pred, np.array([0.1, 0.9, 0.9, 0.6]))
    assert got == {"n": 4.0, "accuracy_3class": 0.5, "accuracy_on_off": 1.0}


def test_chiller_mape_above_the_small_power_leaves_the_tiny_rows_out(cfg, scfg):
    truth = pd.DataFrame({"status": "ok", "W_chiller_W": [0.0, 100.0, 1000.0]})
    pred = pd.DataFrame({"W_chiller_W": [0.0, 300.0, 1100.0]})
    got = evaluate_predictions(truth, pred, 0.0, cfg, scfg).set_index("metric").value
    assert got["MAPE_positive"] == pytest.approx((2.0 + 0.1) / 2)
    assert got[f"MAPE_above_{scfg['chiller_small_W']:g}_W"] == pytest.approx(0.1)
    assert got["MAE"] == error_metrics(truth.W_chiller_W, pred.W_chiller_W)["MAE"]


def test_evaluate_gbm_reports_both_t_j_models_all_chiller_forms_and_the_accuracies(fitted, sample,
                                                                                   split, cfg,
                                                                                   scfg):
    _, probe, sigma = fitted
    got = evaluate_gbm(probe, sigma, sample.iloc[split["val"]], cfg, scfg)
    assert set(got.model) == {"gbm", "gbm_free"} | {f"chiller_{f}" for f in CHILLER_FORMS}
    mode = got[got.quantity == "mode"].set_index("metric").value
    assert {"accuracy_on_off", "accuracy_3class"} <= set(mode.index)
    for name in ("gbm", "gbm_free"):
        assert {"T_j_max", "C1"} <= set(got[got.model == name].quantity)


def test_the_test_stage_writes_every_split_and_the_figure(sample, cfg, scfg, bounds, tmp_path,
                                                          monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    script = importlib.import_module("run_surrogate_gbm")
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(script, "FIG_PATH", tmp_path / "gbm.png")
    monkeypatch.setattr(script, "check_chiller_variant", lambda *_: None)  # tested above
    small = scfg | {"sweeps": {"per_input": 10, "points": 3}}
    path = tmp_path / "test.csv"
    script.test_stage(sample, build_features(sample, cfg), cfg, small, bounds, path)
    table = pd.read_csv(path)
    assert set(table.split) == set(SPLIT_NAMES) and (tmp_path / "gbm.png").stat().st_size > 0
    assert (table.note[table.quantity == "C1"] == SIGMA_LABEL).all()


def test_the_folds_cover_train_and_validation_once_and_never_a_test_row(sample, scfg,
                                                                        monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    script = importlib.import_module("run_surrogate_gbm")
    random = make_splits(sample, scfg)["random"]
    folds = script.fold_splits(sample, scfg)
    held = np.concatenate([f["test"] for f in folds])
    assert len(folds) == scfg["n_folds"]
    assert sorted(held) == sorted(np.r_[random["train"], random["val"]])
    for f in folds:
        used = np.r_[f["train"], f["val"], f["test"]]
        assert len(used) == len(set(used)) and not set(used) & set(random["test"])


@pytest.mark.parametrize("wapes, best", [((0.04, 0.01), "per_mode"), ((0.01, 0.04), "log")])
def test_the_configured_chiller_variant_must_be_the_better_one_on_validation(wapes, best, scfg):
    table = pd.DataFrame({"model": ["chiller_log_expected", "chiller_per_mode_expected"],
                          "quantity": "W_chiller_W", "metric": "WAPE", "value": wapes})
    check_chiller_variant(table, scfg | {"chiller_variant": best})
    other = "log" if best == "per_mode" else "per_mode"
    with pytest.raises(ValueError, match=best):
        check_chiller_variant(table, scfg | {"chiller_variant": other})
