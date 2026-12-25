# Model card: dc-coldplate-twin surrogate

> **Draft.** No final surrogate is chosen yet. This card describes the current candidate system.
> Results on the test rows are **pending** until the choice is made.
> Every error below is against the Python solver, **not against real hardware**.

## What it is

A set of machine-learned models that imitate the steady-state rack solver `solve_rack` of this
repository (direct-to-chip liquid cooling of an AI rack).

| Output | Model |
|---|---|
| Peak junction temperature `T_j_max` [°C] | mean of 5 MLPs, each a correction on a ridge regression that does not see `T_amb` |
| Chiller power `W_chiller_W` | gradient-boosted mode classifier and per-mode regressors |
| Facility-water pump power `W_pump_fws_W` | closed form (cube of the flow fraction) |
| `T_tcs_sup`, `T_tcs_ret`, `P_IT_W`, `W_pump_tcs_W`, `W_fan_W`, `V_tcs_lpm`, `Re_max` | one multi-output MLP |
| `P_total_W` | sum of the five power parts |

The design choices are recorded in `docs/decisions.md` (D31–D37).

## Intended use

- Fast evaluation of many operating points inside the sampling box below, for the optimizer and the
  annual study of this project.
- Every optimizer choice is re-solved with the physics model before it is used.

**Not for:** design or safety decisions on real hardware, control of a real cooling plant, other
racks, chips or coolants, or inputs outside the box.

## Inputs and valid range

| Input | Range | Meaning |
|---|---|---|
| `u` | 0.10 – 1.00 | GPU utilisation |
| `T_amb` | −10 – 45 °C | outdoor dry bulb |
| `T_fws_set` | 15 – 45 °C | facility water set point |
| `s_tcs` | 0.30 – 1.00 | TCS pump speed |
| `V_fws_frac` | 0.40 – 1.20 | facility water flow / design flow |
| `R_tim_Kcm2W` | 0.01 – 0.10 K·cm²/W | thermal interface resistance |
| `phi_UA` | 0.70 – 1.00 | CDU fouling factor |
| `gpus_in_series` | 1 or 2 | plate topology |

Room humidity is not an input: the dew-point constraint is computed from the predicted supply
temperature.

## Training and evaluation data

32 768 solver runs, scrambled Sobol sample of the box (dataset v1). The random split is
70 / 15 / 15 % (train / validation / test). The models here are fitted on the train rows; validation
rows stop the training and choose the tree counts and the ridge penalty, so validation figures are
slightly optimistic. This candidate's fits have not been scored on test rows, but its chiller
method was scored there once in D32 (refit on train + validation: MAPE 4.6 %, WAPE 1.6 %), and so
was the ridge baseline (D31).

## Results (validation rows, 4 914 solved, random split)

| Quantity | Target | Validation | Test |
|---|---|---|---|
| `T_j_max` mean absolute error | ≤ 0.3 K | 0.0013 K | pending |
| `T_j_max` 99th percentile error | ≤ 1.0 K | 0.0070 K (max 0.021 K) | pending |
| `P_total_W` mean relative error | ≤ 1 % | 0.24 % | pending |
| Chiller power mean relative error, chiller on | ≤ 5 % | **5.8 %, missed** | pending |
| Chiller on/off accuracy | ≥ 99 % | 99.6 % | pending |
| False-safe rate, constant σ | ≤ 0.5 % | 0 of 4 320 rows predicted safe | pending |
| False-safe rate near the limit (2 479 new solver points) | ≤ 0.5 % | 0 of 1 308, 95 % upper limit 0.23 % | — |
| 90 % interval coverage, constant σ | 87 – 93 % | 92.9 % (hot rows 86.0 %) | pending |

A row is **false-safe** if the model calls it safe (`T_j_max` + 1.645·σ ≤ 90 °C) although it is not.

Other errors (mean absolute): supply and return temperature 0.05 K, IT power 130 W, fan power 35 W
(99th percentile 677 W), TCS pump power 1.4 W, TCS flow 0.21 L/min. The chiller power error summed
over all rows is 1.4 % of the total chiller power; the 5.8 % mean is driven by small powers.

## Uncertainty

**Proposed, to be confirmed with the final model:** one constant σ = 0.0020 K (the validation RMSE of
`T_j_max`), unscaled, with z = 1.645. It was picked after seeing the near-limit points; it only
widens the margin against the alternative fitted on validation rows.

- On the 2 479 new solver points within 2 K of the 90 °C limit its two-sided 90 % interval covers
  91.2 % and its 95 % upper bound, the side the safety rule uses, 95.6 % (94.8 – 96.4 %).
  With the scale fitted on validation rows instead, the upper bound covers 93.3 % (constant σ) and
  93.8 % (per point), slightly short of 95 %.
- The spread of the 5 MLPs, a per-point σ, was compared with it (D36): 89.4 % coverage unscaled on validation rows. The
  difference in the near-limit interval score was not clearly in its favour, so the simpler constant
  was kept, by a very narrow margin.
- **The constant σ does not follow the model into less familiar inputs.** With models fitted on
  `u` ≤ 0.8, scored on 0.8 < `u` ≤ 0.9 with σ kept from the random split, it covers 56 %.
  This is a stress test: the candidate itself is trained on `u` from 0.10 to 1.00, so loads up to
  1.00 are inside its range.

The intervals cover the surrogate's error only, not the solver's or real hardware's.

## Physics checks

- **Monotonicity** (10 000 one-dimensional sweeps): no wrong step in `u`, `T_fws_set` or
  `R_tim_Kcm2W`. 1.0 % of the `V_fws_frac` sweeps have a wrong step, the largest 0.013 K. Nothing
  guarantees monotonicity.
- **Coolant energy balance:** the predicted return temperature differs from the one implied by the
  predicted IT power, flow and supply temperature by 0.04 K on average, 0.20 K at the 99th
  percentile and 1.1 K at worst (0.6 %, 3.3 % and 10 % of the IT power). The outputs are predicted
  separately, so nothing enforces the balance.
- **Negative power:** fan power is below zero on 14.4 % of rows, down to −379 W. The solver's
  minimum is 0 W.

![Physics checks](reports/figures/surrogate_physics_checks_no_amb.png)

## What drives the outputs (SHAP)

Shapley values (Lundberg and Lee, 2017) over the 8 raw inputs, mean absolute value on 200
validation rows with 100 background rows from train. They describe **the model over this sampling
box**. They are not the Sobol ranking of uncertain parameters in the README, and the two should not
be compared.

| Input | `T_j_max` [K] | `P_total_W` [W] |
|---|---|---|
| `u` | 13.9 | 25 978 |
| `T_fws_set` | 7.8 | 1 090 |
| `V_fws_frac` | 1.97 | 296 |
| `s_tcs` | 1.89 | 193 |
| `gpus_in_series` | 1.39 | 36 |
| `R_tim_Kcm2W` | 1.30 | 213 |
| `phi_UA` | 0.14 | 16 |
| `T_amb` | 0 | 3 869 |

`T_amb` cannot move `T_j_max`: the model does not see it, and brute-force Shapley values give
exactly 0 (the `shap` library leaves below 1e-9 K of rounding).

With a second background sample the order is the same, except that `s_tcs` and `V_fws_frac` swap
places for `T_j_max` (a near tie). Against brute-force Shapley values of the solver itself (4 rows,
5 background rows) the largest difference is 0.0015 K for `T_j_max` and 287 W for `P_total_W`. On
the 4 solver-check rows, single `P_total_W` values differed by up to 287 W and the averages per
input by up to about 80 W.

![SHAP summary](reports/figures/surrogate_shap_no_amb.png)

## Speed

Measured on one laptop (Intel Core Ultra 7 155H, mains power). Single-thread speed on it varies by
about two-fold between sessions, so treat these as rough.

| | Per row | 15.8 million calls (annual study) |
|---|---|---|
| Surrogate, **one row per call** | 45 ms (median) | about 200 h |
| Surrogate, 100 rows per call | 0.82 ms | about 4 h |
| Surrogate, 4 096 rows per call | 0.037 ms | about 11 min |
| Solver, 1 process | 44 ms (median) | about 230 h |
| Solver, 8 processes | 9.2 ms | about 40 h |

The hour totals use the mean time per row (46 ms for one-row surrogate calls, 52 ms for one solver
process), which is higher than the median.

**The surrogate is only faster when it is called in batches.** One row at a time it is about as fast
as one solver process and about five times slower than the solver on 8 processes; most of that time
is the chiller model. The solver itself has been measured between 39 and 90 ms per call on this laptop.

## Known failure modes and artefacts

- **Valid only at the default leakage parameters** (β = 0.012 K⁻¹, f_leak = 0.15, T_ref = 85 °C).
  Thermal runaway is possible at β = 0.03, which the surrogate cannot represent.
- **No guaranteed monotonicity, and negative fan power** (see above). An optimizer can exploit both.
- **The chiller model misses its accuracy target** (5.8 % against 5 %), is piecewise constant, so it
  gives no usable gradient, and has a large relative error at small chiller powers.
- **One row at a time it is not faster than the solver** (see Speed). Call it in batches.
- **Extrapolation is little tested.** The one validation band that is a real extrapolation for
  `T_j_max` is 0.8 < `u` ≤ 0.9 with models fitted on `u` ≤ 0.8: mean error 0.0044 K, about three
  times the in-range value, and the constant σ covers only 56 % (see Uncertainty). An unseen
  topology (two GPUs in series after training on one) has not been evaluated for this candidate;
  the ridge baseline has a 1.8 K mean error there. Test rows are pending.
- **The physics model's own bias is not covered.** Two known upward biases of the solver add about
  +10 K to `T_j_max` at the golden case (about +4 K of it from the spreading formula E7); see the
  README's limitations.

## Reproduce

```bash
pip install -e ".[dev,ml]"
python scripts/run_surrogate_checks.py      # needs the dataset; about 10 min
python scripts/run_surrogate_uq.py --no-amb  # uncertainty and the D36 rules; about 10 min
```

Tables: `reports/surrogate_checks_no_amb_validation_v1.csv`, `reports/surrogate_shap_no_amb_v1.csv`,
`reports/surrogate_timing_no_amb_v1.csv`, and for the uncertainty
`reports/surrogate_uq_no_amb_*_v1.csv`.

## References

- Mitchell, M., Wu, S., Zaldivar, A., et al. (2019). Model cards for model reporting. *ACM
  Conference on Fairness, Accountability, and Transparency (FAccT)*. doi:10.1145/3287560.3287596.
  Record checked in OpenAlex; page numbers not checked.
- Lundberg, S.M., Lee, S.-I. (2017). A unified approach to interpreting model predictions.
  *Advances in Neural Information Processing Systems* (NeurIPS). arXiv:1705.07874.
