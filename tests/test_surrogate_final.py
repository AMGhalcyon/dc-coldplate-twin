"""Model file and test-row scoring of the final surrogate (decisions.md D38, D39).

The fixtures solve a small Sobol sample with the Python solver and fit tiny networks, so no test
row of the operating dataset is read. Only the last test reads a committed file, the model itself.
"""

import importlib
import json

import numpy as np
import pandas as pd
import pytest

from dcct.data.io import stored_table
from dcct.data.sampling import DATASET_SEED, sobol_inputs
from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.solve_rack import solve_rack_batch
from dcct.surrogate.checks import energy_residual, fit_candidate, predict_candidate
from dcct.surrogate.features import INPUT_COLUMNS, build_features
from dcct.surrogate.hybrid import comparison_splits
from dcct.surrogate.models import load_model, save_model
from dcct.surrogate.train import load_surrogate_config, make_splits

MODEL = REPO_ROOT / "models" / "surrogate_final_v1.joblib"
# A CPU other than the one that saved the model rounds the float32 networks differently. Largest
# difference seen on the saving machine across batch sizes, thread counts and a path without AVX2:
# 9e-7 K, 5e-4 W, 1e-7 L/min, 5e-6 in Re_max. The limits are at least 10 times that and far below
# the model's own mean errors (0.0013 K, 0.7 W, 0.0011 L/min, 0.015 in Re_max). Fan and chiller
# power also go through the solver's root finding, hence the 0.01 W of D38.
STORED_ATOL = {"T_j_max": 1e-5, "T_tcs_sup": 1e-5, "T_tcs_ret": 1e-5, "P_IT_W": 0.01,
               "W_pump_tcs_W": 0.01, "W_pump_fws_W": 0.01, "W_fan_W": 0.01, "W_chiller_W": 0.01,
               "P_total_W": 0.01, "V_tcs_lpm": 1e-5, "Re_max": 1e-4}


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def scfg():
    """The real config with tiny networks."""
    real = load_surrogate_config()
    return real | {"mlp": real["mlp"] | {"width": 16, "max_epochs": 10, "batch_size": 64}}


@pytest.fixture(scope="module")
def final():
    return load_config(REPO_ROOT / "config" / "surrogate_final.json")


@pytest.fixture(scope="module")
def sample(cfg):
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    table = sobol_inputs(bounds, 9, DATASET_SEED)
    return stored_table(solve_rack_batch(table, cfg)).reset_index(drop=True)


@pytest.fixture(scope="module")
def candidate(sample, cfg, scfg):
    pytest.importorskip("torch")
    split = comparison_splits(sample, scfg)["random"]
    return fit_candidate(build_features(sample, cfg), sample, split, cfg, scfg)


@pytest.fixture(scope="module")
def script():
    pytest.importorskip("torch")
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("run_surrogate_test")


def _inputs(sample, n=20):
    return sample[sample.status == "ok"][list(INPUT_COLUMNS)].astype(float).iloc[:n]


def _sidecar(path):
    return json.loads(path.with_suffix(".json").read_text())


def _write_sidecar(path, sidecar):
    path.with_suffix(".json").write_text(json.dumps(sidecar))


def _changed_test_rows(sample, scfg):
    changed = sample.copy()
    test = make_splits(sample, scfg)["random"]["test"]
    for column in [*scfg["targets"], "P_total_W"]:
        changed.loc[changed.index[test], column] *= 3.0
    return changed


@pytest.fixture()
def repo(script, candidate, sample, cfg, scfg, final, tmp_path, monkeypatch):
    """A stand-in repository: clean tree and the checks CSV the model must reproduce."""
    state = {"git_commit": "abc", "git_dirty": False, "sha256": {}}
    monkeypatch.setattr(script, "provenance", lambda: dict(state))
    paths = script.script_paths(tmp_path, 1)
    split = comparison_splits(sample, scfg)["random"]
    table, _ = script.score_splits({"random": candidate}, sample, {"random": split}, "val", cfg,
                                   scfg, final)
    paths["checks"].parent.mkdir(parents=True)
    table.assign(model="final").to_csv(paths["checks"], index=False)
    meta = {"created_utc": "2026-12-14", "provenance": {"git_commit": "def"}}

    def save():
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(script, "fit_candidate", lambda *a, **k: candidate)
            script.save_final(sample, meta, cfg, scfg, final, paths)

    def score(data=sample):
        script.score_test(data, cfg, scfg, final, paths)

    return {"paths": paths, "state": state, "save": save, "score": score}


def _no_fit(*args, **kwargs):
    raise AssertionError("a model was fitted before the refusal")


# --- the model file -----------------------------------------------------------------------------


def test_a_saved_final_system_predicts_identically(candidate, sample, tmp_path):
    path = tmp_path / "final.joblib"
    save_model(candidate, path, {"sigma_K": 0.002})
    side = _sidecar(path)
    assert {"scikit-learn", "torch", "numpy", "scipy", "pandas", "joblib",
            "python"} == set(side["versions"])
    assert side["sigma_K"] == 0.002 and len(side["model_sha256"]) == 64
    X = _inputs(sample)
    pd.testing.assert_frame_equal(predict_candidate(load_model(path), X),
                                  predict_candidate(candidate, X), check_exact=True)


@pytest.mark.parametrize("package", ["scikit-learn", "torch"])
def test_loading_refuses_another_version(candidate, tmp_path, package):
    path = tmp_path / "final.joblib"
    save_model(candidate, path, {})
    side = _sidecar(path)
    side["versions"][package] = "0.0.0"
    _write_sidecar(path, side)
    with pytest.raises(RuntimeError, match=f"{package} 0.0.0"):
        load_model(path)


def test_loading_refuses_a_changed_file_but_not_a_changed_config_hash(candidate, tmp_path):
    path = tmp_path / "final.joblib"
    save_model(candidate, path, {"config_sha256": {"surrogate.json": "0" * 64}})
    side = _sidecar(path)
    side["versions"]["torch"] = side["versions"]["torch"].split("+")[0] + "+other"  # build tag
    _write_sidecar(path, side)
    load_model(path)
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(RuntimeError, match="SHA-256"):
        load_model(path)


# --- the energy balance outside the property table ----------------------------------------------


def test_the_energy_residual_marks_only_the_row_outside_the_property_table(sample, cfg):
    rows = sample[sample.status == "ok"].iloc[:3].copy()
    rows.loc[rows.index[1], "T_tcs_ret"] = 500.0
    got = energy_residual(rows, cfg)
    assert got.iloc[1].isna().all()
    assert got.iloc[[0, 2]].notna().all().all()


# --- the scoring script -------------------------------------------------------------------------


def test_saving_refuses_a_dirty_tree_an_existing_file_and_other_metrics(script, repo, sample,
                                                                        cfg, scfg):
    paths = repo["paths"]
    repo["state"]["git_dirty"] = True
    with pytest.raises(RuntimeError, match="uncommitted"):
        repo["save"]()
    repo["state"]["git_dirty"] = False
    committed = pd.read_csv(paths["checks"])
    off = committed.assign(value=committed.value.where(
        ~((committed.quantity == "T_j_max") & (committed.metric == "MAE")), 0.5))
    off.to_csv(paths["checks"], index=False)
    with pytest.raises(RuntimeError, match="differ"):
        repo["save"]()
    moved = committed.assign(note=committed.note.where(
        committed.metric != "coverage_two_sided", "pass (target 0.87 to 0.99)"))
    moved.to_csv(paths["checks"], index=False)  # the config's target is not the reported one
    with pytest.raises(RuntimeError, match="differ"):
        repo["save"]()
    assert not paths["model"].exists()
    committed.to_csv(paths["checks"], index=False)
    repo["save"]()
    with pytest.raises(RuntimeError, match="exists"):
        repo["save"]()


def test_the_sidecar_records_the_run(repo, final, scfg, sample):
    repo["save"]()
    side = _sidecar(repo["paths"]["model"])
    assert side["git_commit"] == "abc" and side["dataset"]["version"] == 1
    assert (side["sigma_K"], side["k"], side["z"]) == (final["sigma_K"], final["k"], scfg["z"])
    assert {"surrogate.json", "surrogate_final.json"} <= set(side["config_sha256"])
    val = comparison_splits(sample, scfg)["random"]["val"]
    assert len(side["check"]["row"]) == 5 and set(side["check"]["row"]) <= set(val.tolist())


@pytest.mark.parametrize("case,message", [("dirty", "uncommitted"), ("results", "exists"),
                                          ("file", "SHA-256"), ("sigma", "sigma_K"),
                                          ("no_hash", "model_sha256")])
def test_the_real_run_refuses_before_any_fit(script, repo, monkeypatch, case, message):
    repo["save"]()
    paths = repo["paths"]
    monkeypatch.setattr(script, "fit_candidate", _no_fit)
    if case == "dirty":
        repo["state"]["git_dirty"] = True
    elif case == "results":
        paths["results"].write_text("split\n")
    elif case == "file":
        paths["model"].write_bytes(paths["model"].read_bytes() + b"x")
    else:
        side = _sidecar(paths["model"])
        if case == "sigma":
            side["sigma_K"] = 0.5
        else:
            del side["model_sha256"]
        _write_sidecar(paths["model"], side)
    with pytest.raises(RuntimeError, match=message):
        repo["score"]()


def test_the_real_run_fits_first_and_judges_the_random_split_only(script, repo, candidate, sample,
                                                                  scfg, monkeypatch):
    repo["save"]()
    splits = make_splits(sample, scfg)
    tests = [set(s["test"].tolist()) for s in splits.values()]
    calls = []

    def fit(*args, **kwargs):
        calls.append("fit")
        return candidate

    def predict(model, inputs):
        if set(inputs.index) in tests:
            calls.append("test")
        return predict_candidate(model, inputs)

    monkeypatch.setattr(script, "fit_candidate", fit)
    monkeypatch.setattr(script, "predict_candidate", predict)
    repo["score"]()
    assert calls == ["fit"] * 3 + ["test"] * 4
    paths = repo["paths"]
    table = pd.read_csv(paths["results"])
    assert set(table.split) == {"random", "extrap_T_amb", "extrap_u", "topology"}
    assert set(table[table.quantity == "acceptance"].split) == {"random"}
    assert {"own_sigma_K", "two_sided_all", "upper_all", "accuracy_3class", "min_W",
            "n_outside_table", "WAPE", "MAPE_above_200_W", "band_n_false_safe"} <= set(table.metric)
    preds = pd.read_parquet(paths["predictions"])
    assert set(preds.split) == set(table.split)
    assert paths["figure"].stat().st_size > 0


@pytest.mark.parametrize("name", ["surrogate.json", "surrogate_final.json"])
def test_changed_settings_stop_the_real_run_but_not_loading_or_the_rehearsal(
        script, repo, candidate, sample, cfg, scfg, final, monkeypatch, name):
    repo["save"]()
    paths = repo["paths"]
    side = _sidecar(paths["model"])
    side["config_sha256"][name] = "0" * 64
    _write_sidecar(paths["model"], side)
    load_model(paths["model"])
    monkeypatch.setattr(script, "fit_candidate", lambda *a, **k: candidate)
    script.rehearse(sample, cfg, scfg, final, script.rehearsal_paths(paths, paths["model"].parent),
                    compare=False)
    monkeypatch.setattr(script, "fit_candidate", _no_fit)
    with pytest.raises(RuntimeError, match=f"{name} changed"):
        repo["score"]()


def test_each_stress_model_is_fitted_on_its_own_split(script, repo, candidate, sample, scfg,
                                                      monkeypatch):
    repo["save"]()
    seen = []

    def fit(features, df, split, *args, **kwargs):
        seen.append(split)
        return candidate

    monkeypatch.setattr(script, "fit_candidate", fit)
    repo["score"]()
    splits = make_splits(sample, scfg)
    for name, got in zip(["extrap_T_amb", "extrap_u", "topology"], seen, strict=True):
        for part in ("train", "val", "test"):
            np.testing.assert_array_equal(got[part], splits[name][part], err_msg=f"{name} {part}")


def test_the_real_run_refuses_other_validation_metrics_before_any_fit(script, repo, monkeypatch):
    repo["save"]()
    path = repo["paths"]["checks"]
    committed = pd.read_csv(path)
    mae = (committed.quantity == "T_j_max") & (committed.metric == "MAE")
    committed.assign(value=committed.value.where(~mae, 0.5)).to_csv(path, index=False)
    monkeypatch.setattr(script, "fit_candidate", _no_fit)
    with pytest.raises(RuntimeError, match="differ"):
        repo["score"]()
    assert not repo["paths"]["results"].exists()


def test_random_test_rows_change_neither_the_saved_model_nor_the_rehearsal(script, sample, cfg,
                                                                          scfg, final, tmp_path):
    tables = []
    for name, data in (("a", sample), ("b", _changed_test_rows(sample, scfg))):
        paths = script.rehearsal_paths(script.script_paths(tmp_path, 1), tmp_path / name)
        tables.append(script.rehearse(data, cfg, scfg, final, paths, compare=False))
        assert paths["results"].stat().st_size > 0 and paths["figure"].stat().st_size > 0
    pd.testing.assert_frame_equal(*tables, check_exact=True)


# --- the committed model ------------------------------------------------------------------------


@pytest.mark.skipif(not MODEL.is_file(), reason="the final model is not committed yet")
def test_the_committed_model_still_gives_its_stored_predictions():
    pytest.importorskip("torch")
    check = _sidecar(MODEL)["check"]
    got = predict_candidate(load_model(MODEL), pd.DataFrame(check["inputs"], index=check["row"]))
    want = pd.DataFrame(check["predictions"], index=check["row"])
    assert set(STORED_ATOL) | {"mode", "C4_infeasible"} == set(want.columns)
    for column, atol in STORED_ATOL.items():
        np.testing.assert_allclose(got[column], want[column], rtol=0, atol=atol, err_msg=column)
    assert (got["mode"] == want["mode"]).all()
    assert (got["C4_infeasible"] == want["C4_infeasible"]).all()
