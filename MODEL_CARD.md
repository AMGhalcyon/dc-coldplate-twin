# Model card: dc-coldplate-twin surrogate

> **Final system chosen (D38); not yet scored on test rows.** Every error below is against the
> Python solver, **not against real hardware**.

## What it is

A fast stand-in for the steady-state rack solver `solve_rack` of this repository (direct-to-chip
liquid cooling of an AI rack). Only the coolant side and the junction temperature are learned; the
facility side is computed with the solver's own equations.

| Output | How it is computed |
|---|---|
| Peak junction temperature `T_j_max` [°C] | **learned:** mean of 5 MLPs, each a correction on a ridge regression that does not see `T_amb` |
| `T_tcs_sup`, `T_tcs_ret`, `P_IT_W`, `W_pump_tcs_W`, `V_tcs_lpm`, `Re_max` | **learned:** one network, a ridge regression per output plus one MLP for the remainder |
| Fan power `W_fan_W`, chiller power `W_chiller_W`, cooling mode | the solver's own dry-cooler dispatch and chiller functions, fed the predicted heat load |
| Facility-water pump power `W_pump_fws_W` | closed form (cube of the flow fraction) |
| `P_total_W` | sum of the five power parts |
| `C4_infeasible` | predicted `T_tcs_ret` above 65 °C, or facility water outside the property table (then fan, chiller and total power are empty) |

**The fan and chiller accuracy comes from using the solver's own equations.** It says nothing
about how well those equations match a real chiller or fan.

The design choices are recorded in `docs/decisions.md` (D31–D38).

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
70 / 15 / 15 % (train / validation / test). The models are fitted on the train rows only, with no
refit on train + validation; validation rows stop the training and choose the ridge penalty, so
validation figures are slightly optimistic. No part of this system has been scored on test rows.

## Results (validation rows, 4 914 solved, random split)

| Quantity | Target | Validation | Test |
|---|---|---|---|
| `T_j_max` mean absolute error | ≤ 0.3 K | 0.0013 K | pending |
| `T_j_max` 99th percentile error | ≤ 1.0 K | 0.0070 K (max 0.021 K) | pending |
| `P_total_W` mean relative error | ≤ 1 % | 0.0011 % | pending |
| Chiller power mean relative error, chiller on | ≤ 5 % | 0.0025 % | pending |
| Chiller on/off accuracy | ≥ 99 % | 100 % | pending |
| False-safe rate | ≤ 0.5 % | 0 of 4 320 rows predicted safe | pending |
| 90 % interval coverage | 87 – 93 % | 92.8 % (hot rows 85.8 %) | pending |
| Fan power | never below 0 W | minimum 0 W | pending |

A row is **false-safe** if the model calls it safe (`T_j_max` + 1.645·σ ≤ 90 °C) although it is not.

Other errors on the same rows:

| Output | Mean absolute | 99th percentile | Largest |
|---|---|---|---|
| Supply temperature `T_tcs_sup` [K] | 0.0022 | 0.010 | 0.030 |
| Return temperature `T_tcs_ret` [K] | 0.0024 | 0.011 | 0.032 |
| IT power [W] | 0.68 | 3.5 | 18 |
| TCS pump power [W] | 0.033 | 0.15 | 1.2 |
| TCS flow [L/min] | 0.0011 | 0.0052 | 0.012 |
| Largest Reynolds number `Re_max` | 0.015 | 0.069 | 0.24 |
| Fan power [W] | 0.0028 | 0.050 | 0.21 |
| Chiller power [W] | 0.028 | 0.36 | 4.0 |
| Total power [W] | 0.71 | 3.7 | 18 |

The cooling mode (free, partial, chiller) is right on every row. The 47 rows marked
`C4_infeasible` are as many as the solver's own C4 count.

### Slopes of total power

Central differences on 200 validation rows, surrogate against solver (the optimizer will need
these):

| Varied input | Mean solver slope | Mean absolute slope error | 99th percentile | Same sign |
|---|---|---|---|---|
| `T_fws_set` [W/K] | 292 | 0.15 | 0.56 | 100 % |
| `s_tcs` [W per unit] | 2 479 | 8.4 | 43 | 100 % |
| `V_fws_frac` [W per unit] | 2 798 | 7.0 | 55 | 100 % |

Mode switches are not covered by the 200 slope rows. A separate check on 58 solver sweeps through
a mode switch (25 `T_fws_set`, 25 `V_fws_frac`, 8 `s_tcs`) found `P_total` within 5.1 W. In the
`T_fws_set` and `V_fws_frac` sweeps the slope sign matched at every switch and the lowest-power
point was the same. It is not a scripted test; Week 4 adds one with the optimizer.

## Uncertainty

One constant σ = 0.0020 K (about the validation RMSE of `T_j_max`), unscaled, with z = 1.645. It
was picked after seeing the near-limit points below; it only widens the margin against the
alternative fitted on validation rows.

- On validation rows the two-sided 90 % interval covers 92.8 % of all rows, 91.8 % of the 220 rows
  within 2 K of the limit and 85.8 % of the 873 rows above 85 °C. The upper bound, the side the
  safety rule uses, covers 96.6 %, 95.0 % and 93.2 %.
- Coverage falls at high load, inside the fitted range (two-sided / upper bound): `u` 0.80 – 0.90
  91.6 / 96.0 %, 0.90 – 0.95 89.2 / 96.3 %, 0.95 – 1.00 81.7 / 90.1 % (263 rows). The largest
  under-prediction of `T_j_max` is 0.021 K. The training workload runs mostly in this range, and
  every optimizer choice is re-solved with the solver.
- On 2 479 new solver points within 2 K of the 90 °C limit (σ unrounded, 0.00202 K) the 90 %
  interval covers 91.2 % and the upper bound 95.6 % (94.8 – 96.4 %). No false-safe point in 1 308
  predicted safe (95 % upper limit of the rate 0.23 %).
- The spread of the 5 MLPs, a per-point σ, was compared with it (D36). The difference in the
  near-limit interval score was not clearly in its favour, so the simpler constant was kept, by a
  very narrow margin.
- **The constant σ does not follow the model into less familiar inputs** (stress splits below).

The intervals cover the surrogate's error only, not the solver's or real hardware's.

## Behaviour outside the fitted range

The same recipe fitted on each stress split's train rows, scored on its validation band (σ kept at
0.0020 K). These are stress tests; the system itself is fitted on the whole box.

| | `T_amb` 29 – 35 °C | `u` 0.8 – 0.9 | one GPU in series only |
|---|---|---|---|
| `T_j_max` MAE / max [K] | 0.0016 / 0.042 | 0.0045 / 0.15 | 0.0021 / 0.080 |
| `P_total_W` largest error [W] | 48 | 116 | 58 |
| Cooling mode right | 100 % | 100 % | 100 % |
| 90 % interval coverage, all / hot rows | 89.6 / 80.6 % | **55.0 / 48.4 %** | **84.5 / 65.8 %** |
| Upper 95 % bound coverage, all / hot rows | 95.1 / 92.2 % | **83.5 / 78.6 %** | 93.1 / 85.8 % |
| False-safe | 0 of 2 689 | 0 of 2 071 | 0 of 1 889 |

The only band that is a real extrapolation for the inputs `T_j_max` depends on is `u` 0.8 – 0.9
with models fitted on `u` ≤ 0.8: there the constant σ is too small by a wide margin, although no
row was false-safe. The last column trains and scores on one GPU in series only; how the system
behaves with two after training on one is not evaluated until the test rows are scored.

## Physics checks

- **Monotonicity** (10 000 one-dimensional sweeps of `T_j_max`): no wrong step in `u`,
  `T_fws_set` or `R_tim_Kcm2W`. 1.0 % of the `V_fws_frac` sweeps have a wrong step, the largest
  0.013 K. Nothing guarantees monotonicity.
- **Coolant energy balance:** the predicted return temperature differs from the one implied by the
  predicted IT power, flow and supply temperature by 0.0022 K on average, 0.010 K at the 99th
  percentile and 0.032 K at worst (0.87 % of the IT power). The outputs are predicted separately,
  so nothing enforces the balance.
- **Negative power:** none. Fan and chiller power come from the solver's functions.

![Physics checks](reports/figures/surrogate_physics_checks_final.png)

## What drives the outputs (SHAP)

Shapley values (Lundberg and Lee, 2017) over the 8 raw inputs, mean absolute value on 200
validation rows with 100 background rows from train. They describe **the model over this sampling
box**. They are not the Sobol ranking of uncertain parameters in the README, and the two should not
be compared.

| Input | `T_j_max` [K] | `P_total_W` [W] |
|---|---|---|
| `u` | 13.9 | 25 947 |
| `T_fws_set` | 7.8 | 1 087 |
| `V_fws_frac` | 1.97 | 284 |
| `s_tcs` | 1.89 | 193 |
| `gpus_in_series` | 1.39 | 18 |
| `R_tim_Kcm2W` | 1.30 | 209 |
| `phi_UA` | 0.14 | 22 |
| `T_amb` | 0 | 3 838 |

`T_amb` cannot move `T_j_max`: the model does not see it, and brute-force Shapley values give
exactly 0 (the `shap` library leaves below 1e-9 K of rounding).

With a second background sample the order is the same, except that `s_tcs` and `V_fws_frac` swap
places for `T_j_max` (a near tie). Against brute-force Shapley values of the solver itself (4 rows,
5 background rows) the largest difference is 0.0015 K for `T_j_max` and 0.77 W for `P_total_W`.

![SHAP summary](reports/figures/surrogate_shap_final.png)

## Speed

Measured on one laptop (Intel Core Ultra 7 155H, mains power) in one session. Single-thread speed
on it varies by about two-fold between sessions, so treat these as rough.

| | Per row (median) | 15.8 million calls (annual study) |
|---|---|---|
| Surrogate, **one row per call** | 24 ms | about 114 h |
| Surrogate, 100 rows per call | 0.43 ms | about 2.1 h |
| Surrogate, 4 096 rows per call | 0.15 ms | about 38 min |
| Solver, 1 process | 63 ms | about 344 h |
| Solver, 8 processes (wall time) | 12 ms | about 55 h |

The hour totals use the mean time per row.

**Batch the calls.** One row at a time the surrogate is about 2.6 times faster than one solver
process and about twice as slow as the solver on 8 processes. **Large batches are slower than with
the earlier candidate** (0.15 against 0.037 ms per row): the facility side runs the solver's
dispatch row by row in Python, about 0.12 ms per row.

## Known failure modes and artefacts

- **Valid only at the default leakage parameters** (β = 0.012 K⁻¹, f_leak = 0.15, T_ref = 85 °C).
  Thermal runaway is possible at β = 0.03, which the surrogate cannot represent.
- **No guaranteed monotonicity** of `T_j_max` (see above). An optimizer can exploit it.
- **`P_total` has kinks** where the cooling mode switches, and the small downward step of the
  solver's dispatch at very low load remains (D22: −1.3 kW at zero load for the golden rack).
- **`P_total` has no analytic gradient yet.** How the optimizer takes it is a Week 4 choice.
- **A row whose facility water would leave the 0–80 °C property table** gets no fan, chiller or
  total power and is marked `C4_infeasible`. No validation row does.
- **The physics model's own bias is not covered.** Two known upward biases of the solver add about
  +10 K to `T_j_max` at the golden case (about +4 K of it from the spreading formula E7); see the
  README's limitations.

## Reproduce

```bash
pip install -e ".[dev,ml]"
python scripts/run_surrogate_checks.py          # needs the dataset; about 14 min
python scripts/run_surrogate_checks.py --bands  # the stress splits
python scripts/run_surrogate_uq.py --no-amb     # uncertainty and the D36 rules; about 10 min
```

Tables: `reports/surrogate_checks_final_validation_v1.csv`, `surrogate_slopes_final_v1.csv`,
`surrogate_bands_final_v1.csv`, `surrogate_shap_final_v1.csv`, `surrogate_timing_final_v1.csv`,
and for the uncertainty study `reports/surrogate_uq_no_amb_*_v1.csv`.

## References

- Mitchell, M., Wu, S., Zaldivar, A., et al. (2019). Model cards for model reporting. *ACM
  Conference on Fairness, Accountability, and Transparency (FAccT)*. doi:10.1145/3287560.3287596.
  Record checked in OpenAlex; page numbers not checked.
- Lundberg, S.M., Lee, S.-I. (2017). A unified approach to interpreting model predictions.
  *Advances in Neural Information Processing Systems* (NeurIPS). arXiv:1705.07874.
