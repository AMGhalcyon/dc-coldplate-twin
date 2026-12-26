"""MLP T_j_max candidates and their input gradients (SPEC §10 model 3; decisions.md D33).

The fixtures solve a small Sobol sample with the Python solver; the operating dataset is not needed.
"""

import copy
import importlib

import numpy as np
import pandas as pd
import pytest

torch = pytest.importorskip("torch")

from dcct.data.io import stored_table  # noqa: E402
from dcct.data.sampling import DATASET_SEED, sobol_inputs  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.props import _table  # noqa: E402
from dcct.physics.solve_rack import solve_rack_batch  # noqa: E402
from dcct.surrogate.evaluate import SIGMA_LABEL  # noqa: E402
from dcct.surrogate.features import (  # noqa: E402
    FEATURE_COLUMNS,
    INPUT_COLUMNS,
    build_features,
    feature_jacobian,
)
from dcct.surrogate.gbm import T_J_FEATURES  # noqa: E402
from dcct.surrogate.hybrid import comparison_splits  # noqa: E402
from dcct.surrogate.mlp import (  # noqa: E402
    CANDIDATES,
    CONTINUOUS_INPUTS,
    LOAD_TARGETS,
    fit_mlp,
)
from dcct.surrogate.models import RidgeSurrogate  # noqa: E402
from dcct.surrogate.train import SPLIT_NAMES, load_surrogate_config, make_splits  # noqa: E402


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def scfg():
    """The real config with a tiny network and few epochs, so the fits take seconds."""
    real = load_surrogate_config()
    return real | {"mlp": real["mlp"] | {"width": 16, "max_epochs": 15, "batch_size": 64},
                   "gbm": real["gbm"] | {"max_iter": 40},
                   "sweeps": {"per_input": 20, "points": 5}}


@pytest.fixture(scope="module")
def bounds():
    return load_config(REPO_ROOT / "config" / "sampling_bounds.json")


@pytest.fixture(scope="module")
def sample(cfg, bounds):
    table = sobol_inputs(bounds, 9, DATASET_SEED)
    return stored_table(solve_rack_batch(table, cfg)).reset_index(drop=True)


@pytest.fixture(scope="module")
def features(sample, cfg):
    return build_features(sample, cfg)


@pytest.fixture(scope="module")
def split(sample, scfg):
    return comparison_splits(sample, scfg)["random"]


@pytest.fixture(scope="module")
def fitted(features, sample, split, cfg, scfg):
    """(train-only models, sigma) by name."""
    return fit_mlp(features, sample, split, cfg, scfg)


def _points(sample, cfg):
    """A few rows whose T_fws_set is clear of the property-table nodes, where the slope jumps."""
    nodes = _table(cfg["hydraulics"]["tcs_fluid"])[:, 0] - cfg["cdu_approach_K"]
    X = sample[list(INPUT_COLUMNS)].astype(float)
    clear = np.min(np.abs(X.T_fws_set.to_numpy()[:, None] - nodes[None, :]), axis=1) > 0.01
    return X[clear].iloc[:12].reset_index(drop=True)


def _central_difference(predict, X, column, step):
    up, down = X.copy(), X.copy()
    up[column] += step
    down[column] -= step
    return (predict(up) - predict(down)) / (2 * step)


def test_the_feature_jacobian_matches_finite_differences(sample, cfg):
    X = _points(sample, cfg)
    got = feature_jacobian(X, cfg)
    assert got.shape == (len(X), len(FEATURE_COLUMNS), len(INPUT_COLUMNS))
    for j, column in enumerate(INPUT_COLUMNS):
        if column == "gpus_in_series":
            continue  # discrete: no derivative
        want = _central_difference(lambda x: build_features(x, cfg).to_numpy(), X, column, 1e-6)
        np.testing.assert_allclose(got[:, :, j], want, rtol=1e-5, atol=1e-5)


@pytest.mark.parametrize("name", CANDIDATES)
def test_the_input_gradients_match_finite_differences(name, fitted, sample, cfg):
    model = copy.deepcopy(fitted[0][name]).double()
    X = _points(sample, cfg)
    got = model.t_j_gradient(X)
    assert list(got.columns) == list(CONTINUOUS_INPUTS)
    for column in CONTINUOUS_INPUTS:
        want = _central_difference(model.predict_t_j, X, column, 1e-6)
        np.testing.assert_allclose(got[column], want, rtol=1e-5, atol=1e-5)


def test_the_torch_ridge_equals_the_scikit_learn_ridge(fitted, features):
    model = fitted[0]["ridge_mlp"]
    want = model.ridge.predict(features)["T_j_max"].to_numpy()
    np.testing.assert_allclose(model.ridge_t_j(features), want, rtol=1e-10)


def test_the_ridge_and_the_scalers_see_the_train_rows_only(fitted, features, sample, split):
    rows = split["train"][(sample.status.to_numpy() == "ok")[split["train"]]]
    model = fitted[0]["ridge_mlp"]
    ridge = RidgeSurrogate(model.ridge.alphas).fit(features.iloc[rows], sample.iloc[rows])
    base = ridge.predict(features)["T_j_max"].to_numpy()
    np.testing.assert_allclose(model.ridge.predict(features)["T_j_max"], base, rtol=1e-12)
    X = features[list(T_J_FEATURES)].iloc[rows].to_numpy()
    residual = (sample.T_j_max.to_numpy() - base)[rows]
    np.testing.assert_allclose(model.x_mean, X.mean(axis=0), rtol=1e-12)
    np.testing.assert_allclose(model.x_std, X.std(axis=0), rtol=1e-12)
    np.testing.assert_allclose(model.y_mean, [residual.mean()], rtol=1e-9, atol=1e-12)
    np.testing.assert_allclose(model.y_std, [residual.std()], rtol=1e-12)


def test_the_same_seed_and_changed_test_rows_give_identical_models(fitted, features, sample,
                                                                   split, cfg, scfg):
    changed = sample.copy()
    test = make_splits(sample, scfg)["random"]["test"]
    for column in scfg["targets"]:
        changed.loc[changed.index[test], column] *= 3.0
    models, sigma = fit_mlp(features, changed, split, cfg, scfg)
    assert sigma == fitted[1]
    for name, model in models.items():
        pd.testing.assert_frame_equal(model.predict(sample), fitted[0][name].predict(sample),
                                      check_exact=True)


def test_weights_are_float32_and_the_multi_output_model_has_no_chiller_target(fitted, scfg):
    assert set(fitted[0]) == set(CANDIDATES)
    for model in fitted[0].values():
        assert all(p.dtype == torch.float32 for p in model.net.parameters())
    assert set(fitted[0]["mlp_multi"].targets) == set(scfg["targets"]) - {"W_chiller_W"}


def test_the_load_network_has_a_ridge_per_target_and_cannot_see_t_amb(features, sample, split,
                                                                     cfg, scfg):
    models, sigma = fit_mlp(features, sample, split, cfg, scfg, names=("ridge_mlp_loads",))
    model = models["ridge_mlp_loads"]
    assert model.targets == LOAD_TARGETS and sigma == {}  # no T_j_max, so no sigma
    ridge = model.ridge.predict(features)
    for target in LOAD_TARGETS:
        np.testing.assert_allclose(model.ridge_target(features, target), ridge[target], rtol=1e-10)
    X = sample[list(INPUT_COLUMNS)].astype(float)
    pd.testing.assert_frame_equal(model.predict(X.assign(T_amb=X.T_amb + 5.0)), model.predict(X),
                                  check_exact=True)
    rows = split["train"][(sample.status.to_numpy() == "ok")[split["train"]]]
    residual = sample[list(LOAD_TARGETS)].to_numpy()[rows] - ridge.to_numpy()[rows]
    np.testing.assert_allclose(model.y_std, residual.std(axis=0), rtol=1e-9)


def test_the_script_writes_every_split_with_the_sigma_label(sample, features, cfg, scfg, bounds,
                                                            tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    script = importlib.import_module("run_surrogate_mlp")
    monkeypatch.setattr(script, "REPO_ROOT", tmp_path)
    path = tmp_path / "mlp.csv"
    script.validation_stage(sample, features, cfg, scfg, bounds, path)
    table = pd.read_csv(path)
    assert set(table.split) == set(SPLIT_NAMES)
    assert (table.note[table.quantity == "C1"] == SIGMA_LABEL).all()
    random = table[(table.split == "random") & (table.model == "mlp_multi")]
    assert {"P_total_W", "W_fan_W"} <= set(random.quantity)
