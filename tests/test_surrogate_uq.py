"""Per-point uncertainty of T_j_max and its calibration (SPEC §10 model 5; decisions.md D34).

The fixtures solve a small Sobol sample with the Python solver; the operating dataset is not needed.
The tests that train networks skip without torch.
"""

import importlib

import numpy as np
import pandas as pd
import pytest

from dcct.data.io import stored_table
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack_batch
from dcct.surrogate.features import INPUT_COLUMNS, build_features
from dcct.surrogate.gbm import T_J_FEATURES
from dcct.surrogate.hybrid import comparison_splits
from dcct.surrogate.models import RidgeSurrogate
from dcct.surrogate.train import SPLIT_NAMES, load_surrogate_config, make_splits
from dcct.surrogate.uncertainty import (
    calibration_factors,
    conformal_quantile,
    cross_calibrate,
    ensemble_predict,
    fit_quantile_gbm,
    interval_report,
    train_distance,
)

Z = 1.645


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def scfg():
    """The real config with a tiny network and few epochs and trees."""
    real = load_surrogate_config()
    return real | {"mlp": real["mlp"] | {"width": 16, "max_epochs": 15, "batch_size": 64},
                   "gbm": real["gbm"] | {"max_iter": 40}}


@pytest.fixture(scope="module")
def sample(cfg):
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    table = sobol_inputs(bounds, 9, DATASET_SEED)
    return stored_table(solve_rack_batch(table, cfg)).reset_index(drop=True)


@pytest.fixture(scope="module")
def features(sample, cfg):
    return build_features(sample, cfg)


@pytest.fixture(scope="module")
def split(sample, scfg):
    return comparison_splits(sample, scfg)["random"]


def _solved_rows(sample, positions):
    return positions[(sample.status.to_numpy() == "ok")[positions]]


def _changed_test_rows(sample, scfg):
    changed = sample.copy()
    test = make_splits(sample, scfg)["random"]["test"]
    for column in scfg["targets"]:
        changed.loc[changed.index[test], column] *= 3.0
    return changed


# --- calibration -----------------------------------------------------------------------------


def test_the_conformal_quantile_is_the_hand_worked_rank():
    scores = np.arange(19, 0, -1, dtype=float)  # 1 .. 19, unsorted
    assert conformal_quantile(scores, 0.90) == 18.0  # ceil(20 * 0.90) = 18th smallest
    assert conformal_quantile(scores, 0.95) == 19.0


def test_too_few_rows_for_the_level_raise():
    with pytest.raises(ValueError, match="too few"):
        conformal_quantile(np.arange(9.0), 0.95)  # ceil(10 * 0.95) = 10 > 9


@pytest.mark.parametrize("sigma", [np.zeros(30), np.full(30, -1.0), np.full(30, np.nan)])
def test_a_sigma_that_is_not_positive_raises(sigma):
    with pytest.raises(ValueError, match="sigma"):
        calibration_factors(np.ones(30), np.zeros(30), sigma, z=Z, coverage=0.90)


def test_both_factors_are_recovered_from_a_known_sigma():
    rng = np.random.default_rng(1)
    sigma = rng.uniform(0.01, 2.0, 200_000)
    truth = 3.0 * sigma * rng.standard_normal(len(sigma))
    got = calibration_factors(truth, np.zeros(len(sigma)), sigma, z=Z, coverage=0.90)
    assert got["two"] == pytest.approx(3.0, rel=0.02)
    assert got["up"] == pytest.approx(3.0, rel=0.02)


def test_the_upper_factor_differs_on_biased_errors():
    rng = np.random.default_rng(2)
    sigma = rng.uniform(0.01, 2.0, 200_000)
    truth = sigma * (rng.standard_normal(len(sigma)) + 1.0)  # the prediction is one sigma low
    got = calibration_factors(truth, np.zeros(len(sigma)), sigma, z=Z, coverage=0.90)
    assert got["up"] == pytest.approx((Z + 1.0) / Z, rel=0.02)
    assert got["two"] < got["up"] - 0.1


def test_no_row_is_scored_with_a_factor_it_helped_to_fit():
    rng = np.random.default_rng(3)
    truth, sigma = rng.standard_normal(200), rng.uniform(0.5, 1.5, 200)
    pred = np.zeros(200)
    k, factors, half_a = cross_calibrate(truth, pred, sigma, seed=7, z=Z, coverage=0.90)
    changed = np.where(half_a, 50.0 * truth, truth)  # change the errors of half A only
    k2, factors2, half_a2 = cross_calibrate(changed, pred, sigma, seed=7, z=Z, coverage=0.90)
    np.testing.assert_array_equal(half_a, half_a2)
    assert half_a.sum() == 100
    for side in ("two", "up"):
        np.testing.assert_array_equal(k[side][half_a], k2[side][half_a])  # fitted on half B
        assert (k2[side][~half_a] != k[side][~half_a]).all()  # fitted on half A
        assert (k[side][half_a] == factors["fit_B"][side]).all()
        assert (k[side][~half_a] == factors["fit_A"][side]).all()
        assert factors2["fit_B"][side] == factors["fit_B"][side]


def test_the_report_counts_the_three_subsets_and_the_false_safe_rows(cfg, scfg):
    truth = pd.DataFrame({"T_j_max": [50.0, 86.0, 89.0, 91.0], "C1": [0.0, 0.0, 0.0, 1.0]})
    pred = np.array([50.0, 86.0, 89.0, 89.0])
    sigma = np.full(4, 0.5)
    got = interval_report(truth, pred, sigma, 1.0, 1.0, cfg, scfg)
    value = got.set_index(["quantity", "metric"]).value
    assert value["interval", "all_n_rows"] == 4
    assert value["interval", "band_n_rows"] == 2  # 89 and 91
    assert value["interval", "hot_n_rows"] == 3  # above 85
    assert value["interval", "all_coverage_two"] == 0.75
    assert value["interval", "all_coverage_up"] == 0.75
    assert value["interval", "all_mean_width_K"] == pytest.approx(2 * Z * 0.5)
    assert value["C1", "n_false_safe"] == 1  # 89 + 0.82 <= 90 although T_j = 91


@pytest.mark.parametrize(("k_two", "k_up", "false_safe"), [(10.0, 1.0, 1), (1.0, 10.0, 0)])
def test_the_c1_bound_uses_k_up_not_k_two(k_two, k_up, false_safe, cfg, scfg):
    truth = pd.DataFrame({"T_j_max": [91.0], "C1": [1.0]})
    got = interval_report(truth, np.array([89.0]), np.array([0.5]), k_two, k_up, cfg, scfg)
    value = got.set_index(["quantity", "metric"]).value
    assert value["C1", "n_false_safe"] == false_safe  # 89 + 0.82·k_up <= 90 only for k_up = 1


# --- distance --------------------------------------------------------------------------------


def test_the_train_distance_matches_brute_force(sample):
    train, other = sample.iloc[:40], sample.iloc[40:60]
    X = train[list(T_J_FEATURES)].to_numpy(float)
    Y = other[list(T_J_FEATURES)].to_numpy(float)
    X_s, Y_s = ((a - X.mean(axis=0)) / X.std(axis=0) for a in (X, Y))
    want = np.sqrt(((Y_s[:, None, :] - X_s[None, :, :]) ** 2).sum(axis=2)).min(axis=1)
    np.testing.assert_allclose(train_distance(train, other), want, rtol=1e-10)
    np.testing.assert_allclose(train_distance(train, train), 0.0, atol=1e-6)


# --- quantile GBM ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def quantile(features, sample, split, cfg, scfg):
    return fit_quantile_gbm(features, sample, split, cfg, scfg)


def test_the_quantile_bounds_are_ordered_and_give_midpoint_and_sigma(quantile, sample):
    mid, sigma, crossed = quantile.predict(sample)
    lo, hi = quantile.bounds(sample)
    assert (lo <= hi).all()
    assert crossed.dtype == bool
    np.testing.assert_allclose(mid, (lo + hi) / 2)
    np.testing.assert_allclose(sigma, (hi - lo) / (2 * Z))


def test_the_quantile_ridge_sees_the_train_rows_only(quantile, features, sample, split):
    rows = _solved_rows(sample, split["train"])
    ridge = RidgeSurrogate(quantile.ridge.alphas).fit(features.iloc[rows], sample.iloc[rows])
    np.testing.assert_allclose(quantile.ridge.predict(features)["T_j_max"],
                               ridge.predict(features)["T_j_max"], rtol=1e-12)


def test_changed_test_rows_change_no_quantile_prediction(quantile, features, sample, split, cfg,
                                                         scfg):
    other = fit_quantile_gbm(features, _changed_test_rows(sample, scfg), split, cfg, scfg)
    for want, got in zip(quantile.predict(sample), other.predict(sample), strict=True):
        np.testing.assert_array_equal(got, want)


# --- ensemble (torch) ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def mlp():
    pytest.importorskip("torch")
    return importlib.import_module("dcct.surrogate.mlp")


@pytest.fixture(scope="module")
def members(mlp, features, sample, split, cfg, scfg):
    return mlp.fit_ensemble(features, sample, split, cfg, scfg)


def test_the_ensemble_is_five_seeds_of_ridge_mlp(members, mlp, features, sample, split, cfg, scfg):
    assert len(members) == scfg["uq"]["n_members"] == 5
    single = mlp.fit_mlp(features, sample, split, cfg, scfg)[0]["ridge_mlp"]  # the D33 model
    np.testing.assert_array_equal(members[0].predict_t_j(sample), single.predict_t_j(sample))
    X = sample[list(INPUT_COLUMNS)]
    each = np.stack([m.predict_t_j(X) for m in members])
    mean, sigma = ensemble_predict(members, X)
    np.testing.assert_allclose(mean, each.mean(axis=0))
    np.testing.assert_allclose(sigma, each.std(axis=0, ddof=1))
    assert (sigma > 0).all()


def test_changed_test_rows_change_no_member_sigma_or_factor(members, mlp, features, sample, split,
                                                            cfg, scfg):
    changed = _changed_test_rows(sample, scfg)
    other = mlp.fit_ensemble(features, changed, split, cfg, scfg)
    rows = _solved_rows(sample, split["val"])
    before, after = (ensemble_predict(m, sample.iloc[rows]) for m in (members, other))
    np.testing.assert_array_equal(after[0], before[0])
    np.testing.assert_array_equal(after[1], before[1])
    factors = [cross_calibrate(t.T_j_max.to_numpy()[rows], *p, seed=scfg["seed"], z=Z,
                               coverage=0.90)[1]
               for t, p in ((sample, before), (changed, after))]
    assert factors[0] == factors[1]


def test_the_script_writes_every_split_both_factors_and_the_figure(mlp, sample, features, split,
                                                                   cfg, scfg, tmp_path,
                                                                   monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    script = importlib.import_module("run_surrogate_uq")
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    path, figure = tmp_path / "uq.csv", tmp_path / "uq.png"
    script.validation_stage(sample, features, cfg, scfg, path, figure, n_jobs=1)
    table = pd.read_csv(path)
    assert figure.stat().st_size > 0
    assert set(table.split) == set(SPLIT_NAMES)
    assert {"ensemble", "constant", "quantile_gbm", "ridge_mlp_single"} <= set(table.model)
    factors = table[(table.split == "random") & (table.quantity == "factor")]
    assert {f"k_{side}_{fit}" for side in ("two", "up") for fit in ("fit_A", "fit_B", "all")} \
        <= set(factors.metric)
    assert table.note[table.quantity.str.startswith("C1")].str.contains("k_up").all()

    # the stress bands score no row that helped to fit the random split's factor
    bands = comparison_splits(sample, scfg)
    used = np.setdiff1d(_solved_rows(sample, bands["extrap_u"]["val"]),
                        _solved_rows(sample, split["val"]))
    n = table[(table.split == "extrap_u") & (table.model == "ensemble")
              & (table.quantity == "interval_recalibrated") & (table.metric == "all_n_rows")]
    assert n.value.item() == len(used)
