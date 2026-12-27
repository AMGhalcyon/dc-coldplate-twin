"""Day 20: save the final surrogate and score its test rows once (SPEC §10; D38, D39).

    python scripts/run_surrogate_test.py                # rehearsal on validation rows only
    python scripts/run_surrogate_test.py --save-model   # clean tree: write models/ (commit it)
    python scripts/run_surrogate_test.py --score-test   # clean tree: the one real run

The rehearsal and the real run share one code path (``score_splits``). The rehearsal takes its rows
from ``comparison_splits``, which has no test entry, writes under build/rehearsal/ and stops if a
value differs from the committed D38 validation reports.

The real run follows the D38 test plan: the committed model for the random split, which alone is
judged against the targets; the three stress models fitted on their own train rows
(``make_splits``) before any test row is predicted; then reports/surrogate_parity_final.png and
reports/surrogate_test_final_v{N}.csv, the CSV last. It refuses a tree with uncommitted changes, an
existing results CSV, a model file that does not match its sidecar and settings changed since the
model was saved. If it crashes after test rows are read, only the bug is fixed, the run is
repeated and D39 records it.
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from dcct.data.io import file_sha256, load_dataset, provenance  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.surrogate.checks import energy_residual, fit_candidate, predict_candidate  # noqa: E402
from dcct.surrogate.features import INPUT_COLUMNS, build_features  # noqa: E402
from dcct.surrogate.hybrid import comparison_splits  # noqa: E402
from dcct.surrogate.models import load_model, save_model  # noqa: E402
from dcct.surrogate.train import (  # noqa: E402
    SPLIT_NAMES,
    SURROGATE_CONFIG,
    _rmse,
    _solved,
    load_surrogate_config,
    make_splits,
)
from run_surrogate import BLUE, GRID, INK, ORANGE  # noqa: E402
from run_surrogate_checks import (  # noqa: E402
    FINAL_CONFIG,
    STRESS_SPLITS,
    acceptance_rows,
    acceptance_values,
    long_rows,
    score,
    signed_metrics,
    split_rows,
)

N_CHECK_ROWS = 5  # validation rows whose predictions the sidecar stores for the CI check (D39)
TABLE_COLUMNS = ["split", "quantity", "metric", "value", "note"]
SPLIT_TITLES = {"random": "random split (acceptance)", "extrap_T_amb": "stress: T_amb ≥ 35 °C",
                "extrap_u": "stress: u > 0.9", "topology": "stress: 2 GPUs in series"}
VAL_TITLES = SPLIT_TITLES | {"extrap_T_amb": "stress: T_amb 29–35 °C",
                             "extrap_u": "stress: u 0.8–0.9", "topology": "stress: 1 GPU only"}


def script_paths(root: Path, version: int) -> dict[str, Path]:
    """The model file, the three outputs and the two D38 reports the run is checked against."""
    reports = root / "reports"
    return {"model": root / "models" / f"surrogate_final_v{version}.joblib",
            "results": reports / f"surrogate_test_final_v{version}.csv",
            "figure": reports / "figures" / "surrogate_parity_final.png",
            "predictions": (root / "data" / "generated"
                            / f"surrogate_test_final_v{version}_predictions.parquet"),
            "checks": reports / f"surrogate_checks_final_validation_v{version}.csv",
            "bands": reports / f"surrogate_bands_final_v{version}.csv"}


def rehearsal_paths(paths: dict[str, Path], root: Path) -> dict[str, Path]:
    """``paths`` with the three outputs moved to ``root``."""
    return paths | {name: root / paths[name].name for name in ("results", "figure", "predictions")}


def predict_split(model, df: pd.DataFrame, split: dict, part: str):
    """Predictions of the scored rows, and of the split's validation rows for its own RMSE."""
    scored = predict_candidate(model, df.iloc[split[part]])
    val = scored if part == "val" else predict_candidate(model, df.iloc[split["val"]])
    return scored, val


def split_table(df, split, part, pred_all, val_pred, cfg, scfg, final,
                judged: bool) -> pd.DataFrame:
    """Every D38 metric of one split; the SPEC §10 verdicts if ``judged``."""
    sigma_K = final["k"] * final["sigma_K"]
    truth, pred, report = score(df.iloc[split[part]], pred_all, sigma_K, cfg, scfg)
    val = df.iloc[_solved(df, split["val"])]
    own_sigma_K = _rmse(val_pred.loc[val.index, "T_j_max"] - val["T_j_max"])
    note = f"constant sigma {sigma_K:g} K (D38)"
    frames = [report.assign(note=np.where(report.quantity == "C1", note, ""))]
    frames += split_rows(truth, pred, pred_all, sigma_K, own_sigma_K, cfg, scfg)
    residual = energy_residual(pred, cfg)
    known = residual.dropna()
    frames += [long_rows("final", "coolant_rise_residual_K",
                         signed_metrics(known.residual_K.to_numpy())),
               long_rows("final", "energy_residual_share",
                         signed_metrics(known.residual_share.to_numpy())),
               long_rows("final", "energy_balance",
                         {"n_outside_table": len(residual) - len(known)})]
    if judged:
        values = acceptance_values(pd.concat(frames), pred)
        frames.append(acceptance_rows(values, final["targets"]))
    return pd.concat(frames, ignore_index=True)


def score_splits(models: dict, df: pd.DataFrame, splits: dict, part: str, cfg: dict, scfg: dict,
                 final: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Predict every split's rows, then score them; only the random split is judged (D38).

    Args:
        models: {split name: fitted system}.
        df: stored dataset rows [-].
        splits: ``make_splits`` or ``comparison_splits``.
        part: ``"val"`` or ``"test"``.
        cfg: full config.
        scfg: ``config/surrogate.json``.
        final: ``config/surrogate_final.json``.

    Returns:
        (metrics in long format ``TABLE_COLUMNS``, predictions with the solver's T_j_max,
        P_total_W and C1 beside them).
    """
    predicted = {name: predict_split(model, df, splits[name], part)
                 for name, model in models.items()}
    tables, preds = [], []
    for name, (pred_all, val_pred) in predicted.items():
        table = split_table(df, splits[name], part, pred_all, val_pred, cfg, scfg, final,
                            judged=name == "random")
        tables.append(table.assign(split=name))
        truth = df.iloc[splits[name][part]]
        preds.append(pred_all.assign(split=name, row=pred_all.index, status=truth["status"],
                                     C1=truth["C1"], T_j_max_true=truth["T_j_max"],
                                     P_total_W_true=truth["P_total_W"]))
    return (pd.concat(tables, ignore_index=True)[TABLE_COLUMNS],
            pd.concat(preds, ignore_index=True))


def differing(table: pd.DataFrame, committed: pd.DataFrame,
              keys: list[str]) -> tuple[pd.DataFrame, int]:
    """Rows in both tables whose values differ (NaN equals NaN), and how many are in both."""
    both = table.merge(committed, on=keys, suffixes=("", "_committed"))
    same = ((both.value == both.value_committed)
            | (both.value.isna() & both.value_committed.isna()))
    return both.loc[~same, [*keys, "value", "value_committed"]], len(both)


def check_validation(table: pd.DataFrame, path: Path) -> int:
    """The random split's validation metrics against the committed D38 report, value for value.

    Returns:
        How many values were compared.

    Raises:
        RuntimeError: a value differs, or a target is not in the report or has other bounds there
            (the note of an acceptance row states them).
    """
    committed = pd.read_csv(path)
    committed = committed[committed.model == "final"]
    mine = table[table.split == "random"]
    diff, n = differing(mine, committed, ["quantity", "metric"])
    targets = [set(zip(t.metric, t.note, strict=True))
               for t in (mine[mine.quantity == "acceptance"],
                         committed[committed.quantity == "acceptance"])]
    if len(diff) or targets[0] - targets[1]:
        raise RuntimeError(f"validation metrics differ from {path.name}:\n{diff.to_string()}")
    return n


def load_checked(path: Path, final: dict, scfg: dict):
    """``load_model`` of a sidecar that records the hash, the margin and the dataset of the config.

    Raises:
        RuntimeError: no hash, another margin or dataset, or ``load_model`` refuses.
    """
    sidecar = json.loads(path.with_suffix(".json").read_text())
    if "model_sha256" not in sidecar:
        raise RuntimeError(f"{path.name}: the sidecar records no model_sha256")
    want = {"sigma_K": final["sigma_K"], "k": final["k"], "z": scfg["z"],
            "dataset_version": scfg["dataset_version"]}
    got = sidecar | {"dataset_version": sidecar.get("dataset", {}).get("version")}
    wrong = [key for key, value in want.items() if got.get(key) != value]
    if wrong:
        raise RuntimeError(f"{path.name}: the sidecar's {', '.join(wrong)} differ from the config")
    return load_model(path)


def plot_parity(preds: pd.DataFrame, table: pd.DataFrame, cfg: dict, scfg: dict, sigma_K: float,
                part: str, path: Path) -> None:
    """Per split: T_j_max parity, P_total parity and the T_j_max error against ±z·σ."""
    lim_C, half_K = cfg["T_j_lim_C"], scfg["z"] * sigma_K
    value = table.set_index(["split", "quantity", "metric"]).value
    titles = SPLIT_TITLES if part == "test" else VAL_TITLES
    names = list(preds.split.unique())
    fig, axes = plt.subplots(3, len(names), figsize=(3.8 * len(names), 10.5), sharex="row",
                             layout="constrained", squeeze=False)
    for row in axes[:2]:  # the error row keeps one y scale per panel, so one split cannot hide
        for ax in row[1:]:  # the others
            ax.sharey(row[0])
            ax.tick_params(labelleft=False)
    for j, name in enumerate(names):
        p = preds[preds.split == name].dropna(subset=["T_j_max_true"])
        error_K = p.T_j_max - p.T_j_max_true
        miss = (p.C1 == 1) & (p.T_j_max + half_K <= lim_C)
        top, middle, bottom = axes[:, j]
        for ax, x, y in ((top, p.T_j_max_true, p.T_j_max),
                         (middle, p.P_total_W_true / 1e3, p.P_total_W / 1e3),
                         (bottom, p.T_j_max_true, error_K)):
            ax.scatter(x, y, s=3, color=BLUE, alpha=0.25, linewidths=0, rasterized=True)
            ax.scatter(x[miss], y[miss], s=16, color=ORANGE, edgecolors=INK, linewidths=0.5)
            ax.grid(color=GRID)
            ax.set_axisbelow(True)
            ax.spines[["top", "right"]].set_visible(False)
        for ax in (top, middle):
            ax.axline((50.0, 50.0), slope=1.0, color=INK, lw=0.8)
        top.axvline(lim_C, color=INK, lw=0.8, ls="--")
        top.axhline(lim_C, color=INK, lw=0.8, ls="--")
        bottom.axvline(lim_C, color=INK, lw=0.8, ls="--")
        for y in (-half_K, half_K):
            bottom.axhline(y, color=INK, lw=0.8, ls=":")
        top.set_title(titles[name], fontsize=10.5, color=INK)
        top.set_xlabel("solver T_j,max [°C]", color=INK)
        middle.set_xlabel("solver P_total [kW]", color=INK)
        bottom.set_xlabel("solver T_j,max [°C]", color=INK)
        notes = ((top, f"MAE {value[name, 'T_j_max', 'MAE']:.4f} K\nfalse-safe "
                       f"{value[name, 'C1', 'n_false_safe']:.0f} of "
                       f"{value[name, 'C1', 'n_pred_safe']:.0f}"),
                 (middle, f"MAPE {100 * value[name, 'P_total_W', 'MAPE']:.4f} %"),
                 (bottom, f"within ±1.645σ: {100 * value[name, 'margin', 'two_sided_all']:.1f} %"))
        for ax, text in notes:
            ax.text(0.03, 0.97, text, transform=ax.transAxes, va="top", fontsize=8.5, color=INK)
    axes[0, 0].set_ylabel("surrogate T_j,max [°C]", color=INK)
    axes[1, 0].set_ylabel("surrogate P_total [kW]", color=INK)
    axes[2, 0].set_ylabel("T_j,max surrogate − solver [K]\n(own y scale in each panel)", color=INK)
    handles = [plt.Line2D([], [], color=INK, ls="--", label=f"T_j limit {lim_C} °C"),
               plt.Line2D([], [], color=INK, ls=":", label=f"±{scfg['z']}·σ, σ = {sigma_K:g} K"),
               plt.Line2D([], [], marker="o", ls="", color=ORANGE, mec=INK,
                          label="false-safe row")]
    fig.legend(handles=handles, loc="outside lower center", ncol=3, frameon=False)
    rows = "test rows" if part == "test" else "validation rows (rehearsal)"
    fig.suptitle(f"Final surrogate against the solver, {rows}, dataset "
                 f"v{scfg['dataset_version']}", x=0.01, ha="left", fontsize=12, color=INK)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def write_outputs(table, preds, paths, cfg, scfg, final, part: str) -> None:
    """Predictions, figure and results CSV; the CSV last, since it marks the run as done."""
    for name in ("predictions", "results"):
        paths[name].parent.mkdir(parents=True, exist_ok=True)
    preds.to_parquet(paths["predictions"], index=False)
    plot_parity(preds, table, cfg, scfg, final["k"] * final["sigma_K"], part, paths["figure"])
    table.to_csv(paths["results"], index=False)


def rehearse(df, cfg, scfg, final, paths, compare: bool = True) -> pd.DataFrame:
    """The real run on validation rows; no test row of the random split is used.

    Args:
        df, cfg, scfg, final: as ``score_splits``.
        paths: ``rehearsal_paths``; the committed model is used once it exists.
        compare: stop if a value differs from the committed D38 reports.
    """
    splits, features = comparison_splits(df, scfg), build_features(df, cfg)
    models = {name: load_checked(paths["model"], final, scfg)
              if name == "random" and paths["model"].exists()
              else fit_candidate(features, df, splits[name], cfg, scfg, n_jobs=-1)
              for name in SPLIT_NAMES}
    table, preds = score_splits(models, df, splits, "val", cfg, scfg, final)
    write_outputs(table, preds, paths, cfg, scfg, final, "val")
    if compare:
        n_random = check_validation(table, paths["checks"])
        bands = pd.read_csv(paths["bands"])
        diff, n_stress = differing(table[table.split != "random"], bands,
                                   ["split", "quantity", "metric"])
        if len(diff):
            raise RuntimeError(f"stress splits differ from the bands report:\n{diff.to_string()}")
        print(f"equal to the committed reports: {n_random} values of the random split, "
              f"{n_stress} of the stress splits")
    return table


def save_final(df, dataset_meta: dict, cfg, scfg, final, paths) -> None:
    """Fit on the random split's train rows, check the validation metrics, write the model file.

    Raises:
        RuntimeError: uncommitted changes, a model file is there already, or a validation metric
            differs from the committed D38 report.
    """
    run = provenance()
    if run["git_dirty"]:
        raise RuntimeError("--save-model: uncommitted changes; commit first")
    path = paths["model"]
    if path.exists() or path.with_suffix(".json").exists():
        raise RuntimeError(f"--save-model: {path.name} or its sidecar exists")
    split = comparison_splits(df, scfg)["random"]
    model = fit_candidate(build_features(df, cfg), df, split, cfg, scfg, n_jobs=-1)
    table, _ = score_splits({"random": model}, df, {"random": split}, "val", cfg, scfg, final)
    n = check_validation(table, paths["checks"])

    rows = _solved(df, split["val"])[:N_CHECK_ROWS]
    inputs = df.iloc[rows][list(INPUT_COLUMNS)].astype(float)
    pred = predict_candidate(model, inputs)
    save_model(model, path, {
        "role": "final surrogate (decisions.md D38), fitted on the random split's train rows",
        "git_commit": run["git_commit"],
        "dataset": {"version": scfg["dataset_version"],
                    "git_commit": dataset_meta["provenance"]["git_commit"],
                    "created_utc": dataset_meta["created_utc"]},
        "sigma_K": final["sigma_K"], "k": final["k"], "z": scfg["z"],
        "config_sha256": run["sha256"] | {p.name: file_sha256(p)
                                          for p in (SURROGATE_CONFIG, FINAL_CONFIG)},
        "check": {"row": rows.tolist(), "inputs": inputs.to_dict("list"),
                  "predictions": pred.to_dict("list")}})
    pd.testing.assert_frame_equal(predict_candidate(load_model(path), inputs), pred,
                                  check_exact=True)
    print(f"equal to the committed report: {n} validation values")
    print(f"wrote {path.name} ({path.stat().st_size / 1e6:.2f} MB) and its sidecar")


def score_test(df, cfg, scfg, final, paths) -> None:
    """The one scoring run on the test rows (D38 test plan).

    Raises:
        RuntimeError: uncommitted changes, results exist, the model does not match its sidecar
            or the committed validation report, or surrogate.json or surrogate_final.json changed
            since the model was saved. All before any test row is predicted.
    """
    if provenance()["git_dirty"]:
        raise RuntimeError("--score-test: uncommitted changes; commit first")
    if paths["results"].exists():
        raise RuntimeError(f"--score-test: {paths['results'].name} exists; the test rows are "
                           "scored once")
    model = load_checked(paths["model"], final, scfg)
    recorded = json.loads(paths["model"].with_suffix(".json").read_text()).get("config_sha256", {})
    changed = [p.name for p in (SURROGATE_CONFIG, FINAL_CONFIG)
               if recorded.get(p.name) != file_sha256(p)]
    if changed:
        raise RuntimeError(f"--score-test: {', '.join(changed)} changed since the model was saved")
    accepted = comparison_splits(df, scfg)["random"]
    table, _ = score_splits({"random": model}, df, {"random": accepted}, "val", cfg, scfg, final)
    check_validation(table, paths["checks"])

    splits, features = make_splits(df, scfg), build_features(df, cfg)
    models = {"random": model}
    for name in STRESS_SPLITS:  # every fit before the first test row is predicted
        models[name] = fit_candidate(features, df, splits[name], cfg, scfg, n_jobs=-1)
        print(f"fitted {name}", flush=True)
    table, preds = score_splits(models, df, splits, "test", cfg, scfg, final)
    write_outputs(table, preds, paths, cfg, scfg, final, "test")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # σ is not in cp1252, the default when piped
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--save-model", action="store_true", help="write the model file")
    mode.add_argument("--score-test", action="store_true", help="the one run on the test rows")
    args = parser.parse_args()
    import torch

    torch.set_num_threads(1)  # the D38 reports were predicted on one thread
    cfg, scfg = load_config(), load_surrogate_config()
    final = load_config(FINAL_CONFIG)
    df, dataset_meta = load_dataset(scfg["dataset_version"])
    df = df.reset_index(drop=True)
    paths = script_paths(REPO_ROOT, scfg["dataset_version"])
    if args.save_model:
        save_final(df, dataset_meta, cfg, scfg, final, paths)
        return
    if args.score_test:
        score_test(df, cfg, scfg, final, paths)
    else:
        paths = rehearsal_paths(paths, REPO_ROOT / "build" / "rehearsal")
        rehearse(df, cfg, scfg, final, paths)
    table = pd.read_csv(paths["results"])
    shown = table[table.quantity.isin(["acceptance", "margin", "mode", "C1"])]
    print(shown.drop(columns="note").to_string(index=False, float_format=lambda v: f"{v:.5g}"))
    print(table[table.quantity == "acceptance"][["metric", "value", "note"]].to_string(index=False))


if __name__ == "__main__":
    main()
