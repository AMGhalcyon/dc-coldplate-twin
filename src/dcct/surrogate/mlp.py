"""MLP surrogates (SPEC §10 model 3; decisions.md D33). The only module that imports torch.

- ``mlp_multi``: the twelve ``FEATURE_COLUMNS`` to every learned target except W_chiller_W, which
  stays with the D32 hurdle.
- ``mlp_t_j``: the seven ``T_J_FEATURES`` to T_j_max.
- ``ridge_mlp``: the ridge (D31) T_j_max plus a T_j-only MLP on (truth − ridge).
- ``ridge_mlp_no_amb``: the same with a ridge base on ``NO_AMB_COLUMNS``, so that T_j_max cannot
  depend on T_amb (D36). Fitted only when named.
- ``ridge_mlp_loads``: one ridge per target of ``LOAD_TARGETS`` on ``NO_AMB_COLUMNS`` plus one MLP
  on ``T_J_FEATURES`` for all the residuals; the TCS side of the final system (D38). Fitted only
  when named.

Inputs and outputs are standardized; SiLU, AdamW, MSE, the learning rate halved on a validation
plateau, early stopping with the best epoch's weights. The ridge and the scalers see train rows
only; validation rows drive the learning rate, the stop and the ridge alpha. Weights are float32
on the CPU, one thread per fit. No model is refit on train + validation and no test row is read.
"""

import copy

import numpy as np
import pandas as pd
import torch
from joblib import Parallel, delayed

from dcct.surrogate.features import (
    FEATURE_COLUMNS,
    INPUT_COLUMNS,
    NO_AMB_COLUMNS,
    build_features,
    feature_jacobian,
)
from dcct.surrogate.gbm import T_J_FEATURES
from dcct.surrogate.models import RidgeSurrogate, tune_alphas
from dcct.surrogate.train import _rmse, _solved

CANDIDATES = ("mlp_multi", "mlp_t_j", "ridge_mlp")
# the TCS outputs the final system learns; the rest follows in closed form (D38)
LOAD_TARGETS = ("T_tcs_sup", "T_tcs_ret", "P_IT_W", "W_pump_tcs_W", "V_tcs_lpm", "Re_max")
# (columns of the ridge base, its targets)
RIDGE_BASES = {"ridge_mlp": (FEATURE_COLUMNS, ("T_j_max",)),
               "ridge_mlp_no_amb": (NO_AMB_COLUMNS, ("T_j_max",)),
               "ridge_mlp_loads": (NO_AMB_COLUMNS, LOAD_TARGETS)}
CONTINUOUS_INPUTS = tuple(c for c in INPUT_COLUMNS if c != "gpus_in_series")


def _ridge_torch(ridge: RidgeSurrogate, F: torch.Tensor, target: str) -> torch.Tensor:
    """One fitted scikit-learn pipeline (scale, degree 2, scale, ridge) in float64 torch."""
    scale, poly, scale_terms, linear = (step for _, step in ridge.pipelines[target].steps)
    F = F[:, [FEATURE_COLUMNS.index(c) for c in ridge.feature_columns]]
    x = (F - torch.tensor(scale.mean_)) / torch.tensor(scale.scale_)
    one = x.shape[1]
    x1 = torch.cat([x, torch.ones(len(x), 1, dtype=x.dtype)], dim=1)
    # Every degree-2 term is a product of two columns; a linear term takes the column of ones.
    pairs = [[i for i, p in enumerate(powers) for _ in range(p)] for powers in poly.powers_]
    a, b = zip(*[(pair + [one])[:2] for pair in pairs], strict=True)
    terms = x1[:, list(a)] * x1[:, list(b)]
    terms = (terms - torch.tensor(scale_terms.mean_)) / torch.tensor(scale_terms.scale_)
    return terms @ torch.tensor(linear.coef_) + float(linear.intercept_)


class MlpModel:
    """A fitted network with its train-row scalers and, for ``ridge_mlp``, its ridge base."""

    def __init__(self, net, columns, targets, scalers, cfg: dict, ridge=None, epochs: int = 0):
        """Args: the network; input feature names; target names; (x_mean, x_std, y_mean, y_std)
        arrays; full config; the ``RidgeSurrogate`` base or None; epochs trained [-]."""
        self.net, self.cfg, self.ridge, self.epochs = net, cfg, ridge, epochs
        self.columns, self.targets = tuple(columns), tuple(targets)
        self.x_mean, self.x_std, self.y_mean, self.y_std = scalers

    def double(self) -> "MlpModel":
        """Cast the network to float64 in place (for the gradient check)."""
        self.net.double()
        return self

    def _forward(self, F: torch.Tensor) -> torch.Tensor:
        """Targets from all ``FEATURE_COLUMNS`` (rows × 12, float64)."""
        idx = [FEATURE_COLUMNS.index(c) for c in self.columns]
        x = (F[:, idx] - torch.tensor(self.x_mean)) / torch.tensor(self.x_std)
        dtype = next(self.net.parameters()).dtype
        y = self.net(x.to(dtype)).double() * torch.tensor(self.y_std) + torch.tensor(self.y_mean)
        if self.ridge is not None:
            y = y + torch.stack([_ridge_torch(self.ridge, F, t) for t in self.targets], dim=1)
        return y

    def ridge_t_j(self, features: pd.DataFrame) -> np.ndarray:
        """T_j_max [°C] of the ridge base alone, evaluated in torch."""
        return self.ridge_target(features, "T_j_max")

    def ridge_target(self, features: pd.DataFrame, target: str) -> np.ndarray:
        """One target of the ridge base alone [unit of the target], evaluated in torch."""
        F = torch.tensor(features[list(FEATURE_COLUMNS)].to_numpy(float))
        return _ridge_torch(self.ridge, F, target).numpy()

    def predict(self, inputs: pd.DataFrame) -> pd.DataFrame:
        """The targets from the raw solver inputs (``INPUT_COLUMNS``), same index."""
        F = torch.tensor(build_features(inputs, self.cfg).to_numpy(float))
        with torch.no_grad():
            y = self._forward(F).numpy()
        return pd.DataFrame(y, columns=list(self.targets), index=inputs.index)

    def predict_t_j(self, inputs: pd.DataFrame) -> np.ndarray:
        """T_j_max [°C]."""
        return self.predict(inputs)["T_j_max"].to_numpy()

    def t_j_gradient(self, inputs: pd.DataFrame) -> pd.DataFrame:
        """dT_j_max/d(input) of every ``CONTINUOUS_INPUTS`` [K per input unit] (SPEC §11.1).

        Autograd to the features, then the analytic ``feature_jacobian`` to the inputs.
        """
        F = torch.tensor(build_features(inputs, self.cfg).to_numpy(float), requires_grad=True)
        y = self._forward(F)[:, self.targets.index("T_j_max")]
        (dF,) = torch.autograd.grad(y.sum(), F)
        gradient = np.einsum("nf,nfi->ni", dF.numpy(), feature_jacobian(inputs, self.cfg))
        columns = [INPUT_COLUMNS.index(c) for c in CONTINUOUS_INPUTS]
        return pd.DataFrame(gradient[:, columns], columns=list(CONTINUOUS_INPUTS),
                            index=inputs.index)


def _scaler(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Mean and standard deviation per column; a constant column is left unscaled."""
    std = a.std(axis=0)
    return a.mean(axis=0), np.where(std > 0, std, 1.0)


def _train(X: np.ndarray, Y: np.ndarray, X_val: np.ndarray, Y_val: np.ndarray, settings: dict,
           seed: int) -> tuple[torch.nn.Module, int]:
    """Train on standardized arrays, in float32.

    Returns:
        (network with the weights of the best validation epoch, epochs run).
    """
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    order = torch.Generator().manual_seed(seed)
    layers, n_in = [], X.shape[1]
    for _ in range(settings["hidden_layers"]):
        layers += [torch.nn.Linear(n_in, settings["width"]), torch.nn.SiLU()]
        n_in = settings["width"]
    net = torch.nn.Sequential(*layers, torch.nn.Linear(n_in, Y.shape[1]))
    X, Y, X_val, Y_val = (torch.tensor(a, dtype=torch.float32) for a in (X, Y, X_val, Y_val))
    optimizer = torch.optim.AdamW(net.parameters(), lr=settings["learning_rate"],
                                  weight_decay=settings["weight_decay"])
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, factor=settings["lr_factor"], patience=settings["lr_patience"])
    best, state, waited, epochs = float("inf"), None, 0, 0
    for _ in range(settings["max_epochs"]):
        epochs += 1
        for batch in torch.randperm(len(X), generator=order).split(settings["batch_size"]):
            optimizer.zero_grad()
            torch.nn.functional.mse_loss(net(X[batch]), Y[batch]).backward()
            optimizer.step()
        with torch.no_grad():
            loss = torch.nn.functional.mse_loss(net(X_val), Y_val).item()
        scheduler.step(loss)
        if loss < best:
            best, state, waited = loss, copy.deepcopy(net.state_dict()), 0
        else:
            waited += 1
            if waited >= settings["stop_patience"]:
                break
    if state is None:
        raise RuntimeError(f"_train: the validation loss was never finite (last {loss})")
    net.load_state_dict(state)
    return net, epochs


def fit_mlp(features: pd.DataFrame, df: pd.DataFrame, split: dict[str, np.ndarray], cfg: dict,
            scfg: dict, n_jobs: int = 1,
            names: tuple[str, ...] = CANDIDATES) -> tuple[dict[str, MlpModel], dict[str, float]]:
    """The three D33 MLP candidates, or those in ``names``, on one split (solved rows only).

    Args:
        features: ``build_features(df)``, every row [-].
        df: stored dataset rows [-].
        split: only ``train`` and ``val`` are read.
        cfg: full config.
        scfg: ``config/surrogate.json`` (``mlp``, ``targets``, ``alphas``, ``seed``).
        n_jobs: networks trained at once [-].

    Returns:
        ({name: model fitted on train}, {name: σ̂ = validation RMSE of T_j_max [K]}, for the
        models that predict T_j_max).
    """
    train, val = _solved(df, split["train"]), _solved(df, split["val"])
    T_j = df["T_j_max"].to_numpy(float)
    targets = [t for t in scfg["targets"] if t != "W_chiller_W"]
    specs = {"mlp_multi": (FEATURE_COLUMNS, targets, df[targets].to_numpy(float), None),
             "mlp_t_j": (T_J_FEATURES, ["T_j_max"], T_j[:, None], None)}
    for name, (columns, base_targets) in RIDGE_BASES.items():
        if name not in names:
            continue
        base_targets = list(base_targets)
        alphas = tune_alphas(features.iloc[train], df.iloc[train], features.iloc[val],
                             df.iloc[val], scfg["alphas"], base_targets, columns)
        ridge = RidgeSurrogate(alphas, columns).fit(features.iloc[train], df.iloc[train])
        residual = (df[base_targets].to_numpy(float)
                    - ridge.predict(features)[base_targets].to_numpy())
        specs[name] = (T_J_FEATURES, base_targets, residual, ridge)
    specs = {name: specs[name] for name in names}
    jobs, scalers = [], []
    for columns, _, Y, _ in specs.values():
        X = features[list(columns)].to_numpy(float)
        (x_mean, x_std), (y_mean, y_std) = _scaler(X[train]), _scaler(Y[train])
        scalers.append((x_mean, x_std, y_mean, y_std))
        jobs.append(((X[train] - x_mean) / x_std, (Y[train] - y_mean) / y_std,
                     (X[val] - x_mean) / x_std, (Y[val] - y_mean) / y_std))
    trained = Parallel(n_jobs=n_jobs)(delayed(_train)(*job, scfg["mlp"], scfg["seed"])
                                      for job in jobs)
    models = {name: MlpModel(net, columns, names, scale, cfg, base_model, epochs)
              for (name, (columns, names, _, base_model)), scale, (net, epochs)
              in zip(specs.items(), scalers, trained, strict=True)}
    sigma_K = {name: _rmse(pd.Series(model.predict_t_j(df.iloc[val]) - T_j[val]))
               for name, model in models.items() if "T_j_max" in model.targets}
    return models, sigma_K


def fit_ensemble(features: pd.DataFrame, df: pd.DataFrame, split: dict[str, np.ndarray],
                 cfg: dict, scfg: dict, n_jobs: int = 1,
                 name: str = "ridge_mlp") -> list[MlpModel]:
    """The deep ensemble: ``ridge_mlp`` once per seed on the same train rows (SPEC §10; D34).

    Members differ in the initialization and batch order only; member 0 has the config seed, so
    it is the D33 ``ridge_mlp``.

    Args:
        features, df, split, cfg, scfg: as ``fit_mlp``; ``scfg["uq"]["n_members"]`` members [-].
        n_jobs: members trained at once [-].
        name: which ridge-plus-MLP candidate, a key of ``RIDGE_BASES`` [-].

    Returns:
        The fitted members, in seed order.
    """
    seeds = [scfg["seed"] + i for i in range(scfg["uq"]["n_members"])]
    fits = Parallel(n_jobs=n_jobs)(
        delayed(fit_mlp)(features, df, split, cfg, scfg | {"seed": seed}, names=(name,))
        for seed in seeds)
    return [models[name] for models, _ in fits]
