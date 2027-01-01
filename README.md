# dc-coldplate-twin

By Anish Gangavaram · [AMGhalcyon on GitHub](https://github.com/AMGhalcyon)

A computer model of the liquid cooling of an AI server rack, and a search for the settings that cool it with less energy.

[![CI](https://img.shields.io/badge/CI-completed-2ea44f?logo=githubactions&logoColor=white)](https://github.com/AMGhalcyon/dc-coldplate-twin/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-3a5146)](LICENSE)

![Python 3.11](https://img.shields.io/badge/Python-3.11-3a5146?logo=python&logoColor=white)
![MATLAB R2023b](https://img.shields.io/badge/MATLAB-R2023b-3a5146)
![NumPy](https://img.shields.io/badge/NumPy-3a5146?logo=numpy&logoColor=white)
![SciPy](https://img.shields.io/badge/SciPy-3a5146?logo=scipy&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-3a5146?logo=pandas&logoColor=white)
![CoolProp](https://img.shields.io/badge/CoolProp-3a5146)
![scikit-learn 1.9](https://img.shields.io/badge/scikit--learn-1.9-3a5146?logo=scikitlearn&logoColor=white)
![PyTorch 2.16](https://img.shields.io/badge/PyTorch-2.16-3a5146?logo=pytorch&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-3a5146?logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-3a5146?logo=plotly&logoColor=white)
![three.js](https://img.shields.io/badge/three.js-3a5146?logo=threedotjs&logoColor=white)
![Blender](https://img.shields.io/badge/Blender-3a5146?logo=blender&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-3a5146?logo=pytest&logoColor=white)

<picture>
<source media="(prefers-reduced-motion: reduce)" srcset="reports/figures/digital_twin_still.webp">
<img src="reports/figures/digital_twin.webp" width="100%" alt="Animated 3D view of the modelled cooling loop: AI rack, heat exchanger, chiller and outdoor cooler, in three solved hours in Phoenix. Cold dawn, 0.5 °C outside: hottest chip 46 °C, cooling 0.4 kW, chiller off. Mild noon, 20.6 °C: chip 78 °C, cooling 1.3 kW, chiller off. Extreme heat, 47.5 °C: chip 90 °C, at its limit, cooling 22.9 kW, chiller on.">
</picture>

*Three solved hours from the full-year run (Phoenix, 2025 weather, AI inference, W32). Model estimates, not measurements. Water flow and fan speeds follow the solved values; the layout is illustrative.*

## Key results

All numbers are model estimates for one 120 kW rack and 2025 weather, not measurements.

- **1.0 to 2.7 % less total energy** (computers plus cooling), or 9 to 22 MWh per rack and year, than keeping the facility water at a fixed 30 °C. The *facility water* is the building's water loop that carries the rack's heat outdoors. This is for three climates with water class *W32*, which means facility water of at most 32 °C.
- **Choosing settings every hour gives only part of that: 0.4 to 1.2 %.** The rest comes from one better fixed setting.
- **Every W32 hour meets every limit.** The physics solver re-checked all 52,560 chosen settings. In the full run, which also covers the warmer W40 water, 105,119 of 105,120 hours were verified under the rule fixed before the run; one W40 hour was 0.0019 K over the 90 °C chip limit and was repaired after the result was seen.
- **In mild weather the best water temperature is about 11 °C above the outdoor air** at 90 % load. Warmer water saves fan power but raises chip *leakage*, the power a chip wastes, which grows with its temperature ([figure](#best-water-temperature)).

**Live app:** [dc-coldplate-twin.streamlit.app](https://dc-coldplate-twin.streamlit.app/)

## 1. The problem: AI chips run hot, and cooling them costs energy

The rack in this study holds 72 graphics processors, each rated 1.4 kW, and gives off about **120 kW** of heat. A liquid carries that heat away through a metal *cold plate* on each chip. Pumps, outdoor fans and sometimes a *chiller* (a refrigeration machine) then move it outdoors, and all of them use electricity: 4.3 kW in the design case below.

<img src="reports/figures/cooling_power.svg" width="640" alt="Bar chart of the electricity that cools the rack in the design case: outdoor fans 3000 W, building water pump 721 W, rack coolant pump 516 W, chiller 16 W. Together 4.3 kW to move 120 kW of heat outdoors.">

*The electricity each part of the cooling uses in the design case.*

## 2. The physics: from chip to outdoor air, in MATLAB and Python

The model follows the heat from each chip through the cold plate and the rack's coolant loop, across a heat exchanger into the facility water, and out through an outdoor cooler with fans, helped by the chiller when fans are not enough. It is written twice, in MATLAB (the reference) and in Python. On the same 1,031 cases the two differ by at most **3.0e-12**, far inside the limit of 1e-8. Checks against textbook limits and published figures are in the [validation table](#validation-status); not every published figure matches.

<img src="reports/figures/cold_plate.webp" width="100%" alt="3D view of one cold plate taken apart above its GPU. From top to bottom: the cover, where coolant goes in and out; the copper base with 0.3 mm channels; the 40 mm wide lid with thermal paste; and the GPU chip, rated 1.4 kW.">

*One cold plate, opened as shown [in the app](#7-try-the-app). Channels, fins and base follow the model's values; the other shapes are illustrative.*

<details>
<summary>Technical details</summary>

The physics core is implemented in MATLAB (`matlab/+dcct`, the reference) and Python (`src/dcct/physics`, its twin, matching to 1e-8): cold plate (E1–E10), GPU leakage coupling, TCS hydraulics and pump, CDU, dry cooler, chiller and the closed-loop rack solver `solve_rack`.

<img src="reports/figures/energy_flow_design.png" width="100%" alt="Two bar charts of the design case. Top: about 120 kW of heat passes from the rack loop through the heat exchanger to the outdoor cooler. Bottom: electricity used for cooling: dry-cooler fans 3000 W, facility pump 721 W, rack pump 516 W, chiller 16 W.">

*Design case: where the heat goes (top) and the electricity used to move it (bottom).*

</details>

## 3. The data: 32,768 solved cases and a year of weather in 3 cities

The physics solver was run on **32,768** combinations of load, weather and cooling settings, and the machine learning learns from these solved cases. The yearly results use hourly weather of 2025 for Phoenix (hot, dry), Ashburn (humid) and Dublin (cool). The load follows two synthetic profiles: AI training, near 90 % all the time, and AI inference, which rises and falls every day.

<img src="reports/figures/annual_inputs.png" width="100%" alt="Three charts: monthly outdoor temperature and dew point in Phoenix, Ashburn and Dublin, and the load of the training and inference profiles over one week.">

*Outdoor temperature and humidity in the three places, and one week of the two load profiles.*

<details>
<summary>Technical details</summary>

Week 2: the 32 768-row operating dataset v1 is generated and checked (D25); it lives in `data/generated/` (not committed) and is explored in `notebooks/02_eda.ipynb` (D26). The global sensitivity study ranks the eight uncertain parameters at three operating points (D27; ranges and indices in `docs/assumptions.md`).

</details>

## 4. The machine learning: what was tried, what failed, what won

A *surrogate* is a fast stand-in that learns to predict what the physics solver would answer. The first model, boosted trees (many small decision trees added together) forced to follow known trends, missed the chip temperature by **0.73 K** on average; without that forcing they reached 0.32 K, still above the 0.3 K target. What worked was to fit a simple curve first and let a model learn only what the curve missed. Small neural networks did that best: the final model is off by 0.0013 K on validation rows, the data held back for comparing models.

<img src="reports/figures/models_tried.svg" width="100%" alt="Dot chart of the mean chip temperature error of ten models on a log scale, from 0.73 K for the first boosted trees to 0.0013 K for the final model. The target is 0.3 K.">

<details>
<summary>Technical details</summary>

Week 3: the surrogate's splits, metrics and two baselines (0-D physics and ridge on 2nd-order polynomials) are in `src/dcct/surrogate/` (D31); they are the bar for the models of the following days, not candidates. Gradient boosting with a chiller hurdle follows (D32): the 5 % chiller power target is met on the random test split, not robust (MAPE 4.6 % on chiller-on rows, WAPE 1.6 %), while the monotone junction temperature misses its target (MAE 0.72 K against 0.3 K). Physics checks, SHAP and timings of the earlier candidates are in D35 and D37.

</details>

## 5. The surrogate: the final fast model, how accurate it is, where not to trust it

The final surrogate learns the chip and coolant temperatures, and takes fan and chiller power from the solver's own equations. On test rows it had never seen, its mean chip-temperature error is **0.0014 K**, and no case it called safe was over the 90 °C limit. Do not trust it on a cooling layout it was not trained on: when the same recipe learned only from one chip per coolant branch and was then used with two in a row, the error rose to 1.4 K, and 262 of the 14,178 cases it called safe were over the limit. Nor should it be used outside the range of inputs it was trained on.

<img src="reports/figures/surrogate_parity_final.png" width="100%" alt="Grid of scatter plots of the surrogate against the solver on test rows. Points lie on the diagonal in three tests and spread widely in the fourth, two GPUs in series, where some unsafe cases are marked.">

*Surrogate against solver. The left column is the main test; the other three are stress tests on conditions held out of training.*

<details>
<summary>Technical details</summary>

**The final surrogate is chosen (D38) and was scored once on its test rows (D39): all eight acceptance targets pass** ([model card](MODEL_CARD.md)): the junction temperature and the coolant side are learned, and fan power, chiller power and cooling mode come from the solver's own functions on the predicted heat load, so their accuracy comes from the solver's equations and not from a model. On the test rows the mean junction temperature error against the Python solver is 0.0014 K with no false-safe row, and total power is within 0.0011 % on average. It does not extrapolate: the same recipe fitted on one GPU in series only is off by 1.4 K on average with two, with 262 false-safe rows of 14 178. It is faster than one solver process even one row at a time, but slower than the solver on 8 processes unless it is called in batches.

Model card: [MODEL_CARD.md](MODEL_CARD.md).

</details>

## 6. The optimizer and the results

Every hour, the optimizer uses the surrogate to search for the facility water temperature, rack pump speed and facility water flow that need the least energy, and the physics solver re-checks each choice. Against water held at a fixed 30 °C, the modelled yearly saving is **1.0 to 2.7 %** of total energy. A better fixed setting, picked with the whole year's weather known in advance, is the larger part of it in Phoenix and Dublin; in Ashburn, choosing every hour matters more.

<img src="reports/figures/energy_saving.svg" width="100%" alt="Bar chart of the modelled yearly energy saving against fixed 30 °C water, split into better fixed setting and hourly control. Phoenix: inference 2.7 %, training 2.1 %. Ashburn: inference 1.8 %, training 1.3 %. Dublin: inference 1.5 %, training 1.0 %. The better fixed setting is the larger part in Phoenix and Dublin, hourly control in Ashburn. 0 of 52,560 modelled hours are over a limit.">

*Fixed 30 °C water is policy B W32. The better fixed setting is tuned with full-year hindsight. All policies and W40 are in the [results section](#results-policies-a-b-and-c).*

What we expected, and what we found:

- **Warm water removes most chiller hours in Dublin and Ashburn.** It does. In training hours, going from 18 to 30 °C water, Dublin falls from 4283 chiller hours to 37 and Ashburn from 5203 to 1812.
- **There is a best water temperature in between, because warm water makes chips leak more.** There is, in mild weather. What balances the leakage is fan power, not chiller power.
- **Settings chosen every hour beat fixed warm water in hot climates.** They used less energy in all 12 cases, but much of the gain does not need hourly control.
- **Two chips in a row save pump power, but the second chip limits them.** Both hold. At the same flow through each cold plate the pump used 62 to 64 % less power, and the second chip was the hottest, 4.8 to 8.0 K hotter than with one chip per branch. Total energy changed by under 0.2 %.

<details>
<summary>Technical details</summary>

All values are model estimates for one 120 kW rack and 2025 weather, not measurements.

- **Optimized settings use 1.0–2.7 % less total energy** (IT + cooling), or 9–22 MWh per rack and year, than fixed 30 °C facility water, at three climates (water class W32).
- **Hourly control alone gives only part of that: 0.4–1.2 % of the fixed-water energy.** The rest comes from a better fixed setting, which is the larger part in Phoenix and Dublin; in Ashburn hourly control is the larger part.
- **Every W32 hour meets every limit.** The physics solver re-checked all 52,560 chosen settings. In the full run with W40, 105,119 of 105,120 hours were verified under the rule fixed before the run; one W40 hour was 0.0019 K over the 90 °C chip limit and was repaired after the result was seen (D41).
- **In mild weather, the best water temperature is about 11 °C above the outdoor air at 90 % load.** Warmer water saves fan power but makes the chips leak more; the chiller is already off ([figure](#best-water-temperature)).

Week 4: the operational optimizer chooses the three set points on the surrogate and re-checks every choice with the solver; it passes V-OPT on 20 conditions (D40). Policy C, optimized every hour of the year, and the best fixed setting are compared with policies A and B (D41; [results](#results-policies-a-b-and-c)).

**One chip per coolant branch against two in series** (D47; 20 °C outside, same flow through each cold plate; `scripts/run_series_topology.py`, `reports/series_topology_v1.csv`). Model estimates.

| Load | Facility water | Pump power, one per branch | Pump power, two in series | Hottest chip, one per branch | Hottest chip, two in series |
|---|---|---|---|---|---|
| 0.6 | 18 °C | 510 W | 195 W | 50.5 °C | 55.4 °C |
| 0.6 | 24 °C | 513 W | 196 W | 56.7 °C | 61.5 °C |
| 0.6 | 30 °C | 515 W | 187 W | 63.0 °C | 67.9 °C |
| 0.9 | 18 °C | 511 W | 185 W | 64.9 °C | 72.2 °C |
| 0.9 | 24 °C | 513 W | 186 W | 71.1 °C | 78.2 °C |
| 0.9 | 30 °C | 516 W | 188 W | 77.4 °C | 84.4 °C |
| 1.0 | 18 °C | 511 W | 185 W | 69.7 °C | 77.7 °C |
| 1.0 | 24 °C | 514 W | 187 W | 75.9 °C | 83.7 °C |
| 1.0 | 30 °C | 516 W | 188 W | 82.2 °C | 89.9 °C |

At each layout's own lowest-power pump speed, two in series uses 17 to 41 W more pump power, runs 2.3 to 3.2 K hotter and uses less total power in 8 of the 9 conditions.

</details>

## Results: policies A, B and C

Policy A holds the facility water at 18 °C and policy B at the W-class limit minus 2 K (30 °C for W32, 38 °C for W40). Policy C chooses the water temperature, the chip-loop pump speed and the facility water flow for every hour. The best fixed setting is one choice of the same three for the whole year, tuned with full-year hindsight, so it is a stricter comparison than an operator could have set in advance.

<details>
<summary>Technical details</summary>

![Change in annual energy of policies A and C and the best fixed setting against B W32, per climate and workload](reports/figures/policy_comparison_w32.png)

![Policy C's saving over policy B of the same W-class, split into better fixed setting and hourly control, for W32 and W40](reports/figures/saving_split.png)

- **Policies A and B W40 do not meet the same limits as C.** A breaks the dew-point limit C2 for 1 to 1,579 h in five of the six cases, and B W40 breaks the junction limit C1 for 370 h in training.
- **C does not generally run the chips at 90 °C.** Hours above 89.9 °C: Phoenix 14–35 %, Ashburn 3–6 %, Dublin below 0.1 %. C's IT energy is higher than B W32's only in Phoenix.

Details: `reports/policy_c_v2.md`, `reports/best_fixed_v1.md`, `docs/decisions.md` D41.

</details>

### Best water temperature

In mild weather there is a water temperature that uses the least total power: colder water costs fan power and warmer water costs leakage.

<details>
<summary>Technical details</summary>

![Total power against the facility water set point at four outdoor temperatures, and the change of leakage, fan, chiller and pump power around the optimum at 20 °C outside](reports/figures/leakage_optimum.png)

- **An interior optimum exists in mild weather** (5 to 30 °C outside at 90 % load). It comes from chip leakage: without the temperature feedback, total power keeps falling up to 45 °C, the end of the range. What balances the leakage is fan power, not chiller power.
- **Hotter or colder, the lowest point leaves the 15–45 °C range studied.** It follows the outdoor air, about 9 to 12 K above it (checked beyond the range after the run). At 40 °C outside the 90 °C chip limit sets the best allowed water temperature (41.75 °C); that is a limit, not an optimum.
- **The curve is flat and the position is uncertain.** Total power stays within 0.1 % of the lowest over about 3 to 4 K, and the leakage parameter ranges move the optimum from 28.75 to 35.25 °C at 20 °C outside. Model estimates with fixed pump speed and facility flow; settings above 40 °C need water class W45 (D42).

</details>

## Annual results (policies A and B)

The same rack was also solved hour by hour for a year with the water held cold (policy A, 18 °C) and warm (policy B).

<details>
<summary>Technical details</summary>

One ERA5 year (2025) at three climates, solved hour by hour with the steady-state rack solver (210 240 solves, no failed hour; a MATLAB re-solve of 1024 stratified hours agrees to 2.8e-12 against the 1e-8 tolerance). Policy A holds the facility water at 18 °C; policy B at the W-class limit minus 2 K (B_W32 30 °C, B_W40 38 °C). Pump speed is fixed at s_tcs = 0.76. All values are model-estimated, under stated assumptions (D14, D27, D28, D29), not measurements.

![Monthly energy above policy A's IT](reports/figures/annual_monthly_energy_v1.png)

Total annual energy, IT + cooling [MWh] (`reports/annual_v1.csv`):

| Site | Workload | A | B_W32 | B_W40 |
|---|---|---|---|---|
| Phoenix | inference | 855.3 | 807.6 | 790.6 |
| Phoenix | training | 1077.2 | 1016.9 | 998.3 |
| Ashburn | inference | 800.9 | 773.1 | 776.0 |
| Ashburn | training | 1010.8 | 979.0 | 981.8 |
| Dublin | inference | 770.9 | 764.1 | 774.1 |
| Dublin | training | 978.1 | 968.5 | 979.5 |

- **H1 holds: warm water removes most chiller hours in Dublin and Ashburn.** Training chiller hours, A to B_W32 to B_W40: Dublin 4283 to 37 to 0, Ashburn 5203 to 1812 to 186 (Phoenix 7771 to 4618 to 2421). Chiller energy falls faster than the hours (Ashburn W32: −65 % hours, −91 % energy).
- **W32 against W40 depends on the climate.** W40 saves cooling energy but adds IT leakage (+12.9 MWh training against W32). Training, W40 minus W32 in total energy: Dublin +11.1 MWh, Ashburn +2.8 MWh, Phoenix −18.6 MWh. The choice at Phoenix and Ashburn flips within the D27 range of the leakage parameters, which are not measured for this GPU class; only Dublin favours W32 in every variant.
- **pPUE alone picks the wrong set point** in 4 of 6 site × workload cases: the leakage added by warmer water sits in the IT denominator.
- **B_W40 breaks the junction limit C1 for 370 h (4.2 %) in training,** in the hours with u ≥ 0.986, at every site; policy B at W32 has none.
- **A Phoenix cold bias of 0.9 K** in ERA5 raises cooling energy by 4.5 to 8.6 % and changes no ranking of the set points.

Details, the checks and the leakage sensitivity: `reports/annual_v1.md`, `docs/decisions.md` D29. The monthly figure stacks energy above policy A's IT (D29), not the full IT energy.

</details>

<a id="interactive-app"></a>

## 7. Try the app

The same model runs as a web app with **three pages**. [Open the live app](https://dc-coldplate-twin.streamlit.app/); it is on free hosting, so the first visit after a quiet spell is slow.

- **Live twin:** set the load, the weather and three cooling settings, and see the solved loop on a 3D model with the chip temperature, the power parts and every limit. A button searches for the setting that uses the least power.
- **How it works:** scroll from the whole loop down to the chip and back out to the outdoor air, one step of the physics at a time.
- **Annual results:** the three policies over a year of weather.

Run it on your computer:

```bash
pip install -e ".[dev,torch,app]"
streamlit run app/streamlit_app.py      # from the repository root
```

<details>
<summary>Technical details</summary>

The three pages are recorded in `docs/decisions.md`, D43 and D44.

To host it on [Streamlit Community Cloud](https://share.streamlit.io): create an app from this repository with branch `main` and file `app/streamlit_app.py`, and **select Python 3.11 under Advanced settings before deploying**. It installs `app/requirements.txt`. A free app sleeps when nobody visits, so the first visit after that is slow.

</details>

<a id="limitations"></a>

## 8. Limitations

- Everything is a model estimate. Nothing has been checked on real hardware.
- Chip leakage values are assumed, not measured for this chip, and they can change which water temperature wins.
- Chip temperature is likely too high: two simplifications add about 9.8 K in the design case.
- The weather is one year on a 25 km grid, and every hour is treated as steady, with no warm-up or cool-down.
- The surrogate is only valid inside the range of inputs and the layout it was trained on.
- Freezing of the outdoor cooler's coil in cold weather is not modelled.

<details>
<summary>All limitations</summary>

- **Junction temperature and GPU power are conservative: two biases stack, and leakage feedback amplifies them.** Leakage is evaluated at the peak junction temperature, which already includes two upward biases:
  - **Lee spreading (E7).** Lee et al.'s closed form for the centre spreading resistance is 31 % above the exact axisymmetric series at the golden case (R_base 0.011795 vs 0.009024 K/W). It stays at or above the exact value over ε = 0.3–0.9 and base thickness 1–4 mm (`tests/test_spreading_exact.py`). Lee et al. report their closed forms to be within ±10 % of exact results, without saying where the largest errors occur (Yovanovich et al. 1998, p. 173). At the golden plate (ε 0.667, τ 0.059, Bi 5.1) the centre formula (E7) is +36.5 % on the spreading term (+30.7 % on R_base) against the exact series, while Lee's area-average formula (eq. 27) is −4.2 % (−3.3 % on R_base). (Yovanovich, Culham & Teertstra (1998), *IEEE Trans. CPMT-A* 21(1), 168–176, doi:10.1109/95.679046, eqs. 27–30 and p. 173.)
  - **Co-located hot spot (E9).** The spreading peak and the coolant outlet temperature are added as if they were at the same point.

  Because leakage grows with that peak temperature, both biases also raise P_gpu, which raises T_j a little further. At the golden case (T_in 35 °C, u = 1), relative to an exact-spreading, mid-length-coolant estimate:

  | Bias | T_j | Leakage |
  |---|---|---|
  | Lee spreading | +4.2 K (3.9 K before feedback) | about +10 W |
  | Co-located hot spot | +5.7 K | +14 W |
  | Together | +9.8 K | +23 W |

  The combined effect is slightly less than 4.2 + 5.7 K because the leakage feedback makes T_j convex in R_total.

  Plate-size and base-thickness sweeps are biased toward small plates and thin bases. A finite-element check is deferred to V14. See `docs/decisions.md` D12 and `docs/physics.md` §5.3.
- **Plate-curve comparison (V10) uses vendor data.** The reference points (0.031 / 0.017 / 0.012 °C/W at 0.3 / 1.5 / 3 L/min) are MSI's, from a sponsored StorageReview article with undisclosed reference definitions. They are a plausibility check, not a calibration (`docs/validation.md`).
- **The plate-resistance check (V11) is magnitude-only.** At the golden flow the plate is 0.58–1.26× of ~0.02 °C/W, depending on the definition. The source was not read, so its definition and contact area are unknown (`docs/validation.md`).
- **Chiller savings from a warmer setpoint depend on an assumed condenser approach.** The model gives 3.47 %/K at 18 °C / 35 °C, above the 2–3 %/K rule of thumb, mainly because the lift is small there. With ΔT_c = 20 K instead of the assumed 10 K it would be 2.73 %/K (V12, `docs/validation.md`).
- **Pump power is optimistic at low speed and low load.**
  - Pump efficiency follows the affinity laws (η depends on V̇/s only), so there is no low-speed efficiency loss. Sârbu & Borza's correction would add about 1.5 % W at s = 0.76 and 7.4 % at s = 0.3.
  - η_mot = 0.80 is a rated-load value held constant. The drive alone drops to 0.92 at 50 % load (0.77 combined); motor part-load is not in the sources, so the real value is lower still.
  - See `docs/decisions.md` D18.
- **Dry-cooler coil freezing is not modelled.** At cold ambient and low load the bypass holds T_fws_sup at its setpoint while the water through the coil can leave below 0 °C. `solve_rack` reports that coil outlet (`T_coil_out_C`) and sets `coil_freeze_risk`; it does not stop the run. Real units use glycol in the dry-cooler circuit or drain it down (`docs/decisions.md` D20).
- **The golden rack needs a small chiller trim.** The dry cooler is sized for exactly 120 kW, but the solved load including pump heat is 120.86 kW, so the design point runs in `partial` mode with a 301 W trim (16 W electrical) (D20).
- **Fan speed is not traded against the chiller.** Only at full fan does the dispatch compare "full fan plus trim" with "chiller alone" and take the cheaper (D22), which keeps cooling power continuous there. At very low load the partial window vanishes and the switch from free cooling to chiller-only drops P_cool in a step (−1.3 kW at u = 0). The reason is the Carnot-fraction chiller COP, which is optimistic at low lift.
- **Faster TCS pumping can raise T_j at low load, and the model probably overstates this.** Q_other (8.4 kW) is added to the TCS return with no flow of its own (a modelling simplification), so the loop's heat per unit flow exceeds a GPU's. When the CDU is also water-side limited, T_j_max has a minimum in s_tcs instead of falling all the way (`docs/physics.md` §6, `docs/decisions.md` D23).
- **The annual results depend on the leakage parameters and on a fixed pump speed.** β and f_leak are not measured for this GPU class (D27 ranges 0.01–0.03 and 0.05–0.20); moving one to the end of its range flips the W32 against W40 ranking at Phoenix (β = 0.03) and Ashburn (f_leak = 0.05) but not at Dublin (D29). Pump speed is held at s_tcs = 0.76 in every hour of policies A and B, so their table does not include any saving from slowing the pump, and hours are steady state with no transients.
- **Annual weather is one ERA5 year on a 25 km grid, and room humidity is derived, not measured.** Against airport stations (1 Jan–25 Aug 2025; the station data ends there) ERA5 is 0.9 K cooler on average at Phoenix with about 5 % fewer hours above 35 °C, so Phoenix cooling energy is likely slightly optimistic (the bias may partly be the airport's urban heat island; the T_amb + 0.9 K run raises Phoenix cooling energy by 4.5 to 8.6 % and changes no ranking of the set points, D29); the Dublin cell is 19 km from the airport. Room humidity enters only the dew-point check C2, in two scenarios: uncontrolled (room dew point = outdoor dew point, primary) and controlled (RH capped at 0.70). Only high humidity matters: with the cap C2 can bind only where T_tcs_sup is below 20.2 °C (policy A at low load), and never in policy B. T_amb outside the dataset range (−10 to 45 °C) occurs for 38 h at Phoenix and 32 h at Ashburn: the surrogate's learned parts do not use T_amb, and in the policy C audit the largest errors in those hours were about the same as elsewhere (`docs/decisions.md` D40, D41).
- **Policy C's settings hold only inside what was modelled.** Many of its cold hours sit at the 15 °C lower bound of the facility water set point (up to 29 % of a case's hours, in Ashburn); the bound is the dataset's, so what lies below it is not known. The settings were chosen and checked only at the default leakage parameters (D41).

</details>

## Quick start

In a Python 3.11 environment, from the repository folder:

```bash
pip install -e ".[dev]"
dcct solve --load 0.9 --outdoor 20   # chip temperature, power and limits for one hour
pytest                               # the test suite
```

<details>
<summary>All commands</summary>

```bash
conda activate dcct
pip install -e ".[dev]"
python scripts/make_property_tables.py
pytest                             # default suite; slow tests are deselected
pytest -m slow                     # slow tests (V5 1024-point sweep, V7 300 examples); run separately from coverage
ruff check .
python scripts/v6_cross_check.py   # V6 MATLAB-vs-Python check: needs the MATLAB Engine, ~15 min
python scripts/generate_dataset.py --version 1   # 32 768-row dataset: MATLAB Engine, 8 processes, ~1.3 h (--backend python without MATLAB)
python scripts/run_sensitivity.py                # Sobol indices and figure (D27): 30 720 solves, ~10 min on 8 processes, no MATLAB
python scripts/download_weather.py             # ERA5 weather for the 3 climates (D28): needs network, ~10 s, cached in data/weather/ (gitignored)
python scripts/run_annual.py --gate              # annual runs (D29): one-week trial per site first
python scripts/run_annual.py --version 1         # 210 240 solves, ~25 min on 8 processes, no MATLAB; needs a clean git tree
python scripts/run_annual.py --version 1 --spot-check            # MATLAB re-solve of 1024 hours, needs the MATLAB Engine
python scripts/run_annual.py --version 1 --leakage-sensitivity   # W32 vs W40 at the ends of the D27 leakage ranges, ~22 min
python scripts/run_annual.py --version 1 --reports               # rewrite tables and the monthly figure from the stored run
python scripts/run_surrogate.py                  # surrogate baselines (D31): metrics CSV, parity figure, saved ridge; needs the dataset, ~25 s, no MATLAB
python scripts/run_surrogate_gbm.py              # gradient boosting (D32), validation rows only, ~25 s
python scripts/run_surrogate_gbm.py --test       # D32 on the test rows of all four splits: metrics CSV and figure, ~70 s
python scripts/run_surrogate_gbm.py --folds      # D32: 5-fold spread of the chiller error on train + validation rows, ~70 s
python scripts/run_surrogate_hybrid.py           # residual-hybrid T_j (D33), validation rows only: metrics CSV, ~60 s
pip install -e ".[dev,torch]"     # only needed for the MLP
python scripts/run_surrogate_mlp.py              # MLPs (D33), validation rows only: metrics CSV, ~5 min
python scripts/run_surrogate_uq.py               # per-point uncertainty of T_j (D34), validation rows only: metrics CSV and figure, ~5 min
python scripts/run_surrogate_uq.py --near-limit  # D34: the same methods on new solver points near the 90 °C limit: CSV, ~4 min
python scripts/run_surrogate_uq.py --no-amb      # D36: ridge base without T_amb, both stages and the rules, ~10 min
pip install -e ".[dev,ml]"                       # only needed for the next line (shap)
python scripts/run_surrogate_checks.py           # D38: validation report of the final surrogate (metrics, checks, slopes, SHAP, timing), ~14 min
python scripts/run_surrogate_checks.py --bands   # D38: the same recipe on the validation bands of the stress splits
python scripts/run_surrogate_test.py             # D39: the test scoring rehearsed on validation rows, ~11 min (the test rows are scored once)
python scripts/run_policy_c.py                   # policy C (D41): trial of a few hours; --run is the full year, ~5 h on 8 processes, needs a clean git tree
python scripts/run_best_fixed.py                 # best fixed setting (D41): trial; --run is the full year, ~30 min, needs policy C v2
python scripts/plot_policy_results.py            # the two figures of the results section, from reports/*.csv
python scripts/plot_readme_figures.py            # the energy saving drawing at the top, from reports/*.csv
python scripts/plot_readme_figures.py --twin     # the 3D figure at the top (D44): solves its three hours again, renders in headless Chrome, ~1 min
python scripts/run_leakage_optimum.py            # leakage-optimum study (D42): 5 808 solves, ~1 min; --matlab adds the MATLAB check
pip install -e ".[dev,notebook]"   # only needed to run notebooks/
PYTHONUTF8=1 jupyter execute --inplace notebooks/02_eda.ipynb   # needs the dataset; in cmd: set PYTHONUTF8=1 first
```

</details>

Designed, directed and validated by Anish Gangavaram, who made the final modelling and design decisions (docs/decisions.md). The physics uses published correlations, cited in the references. Implementation and drafting were done with AI assistance (Claude Code) under his direction, and he reviewed and approved the results.

See `docs/` for decisions, assumptions and physics derivations.

## Status history

The project was built in weekly steps, each checked before the next one started.

<details>
<summary>Status by week</summary>

Physics-based digital twin + ML surrogate + risk-aware optimizer for direct-to-chip liquid cooling of an AI rack.

**Status: Week 1 checks met in both languages: V1–V9 and V13 (V7 restated for pump speed, D23); V10–V12 reported. Week 1 signed off by owner (2026-12-12).** The physics core is implemented in MATLAB (`matlab/+dcct`, the reference) and Python (`src/dcct/physics`, its twin, matching to 1e-8): cold plate (E1–E10), GPU leakage coupling, TCS hydraulics and pump, CDU, dry cooler, chiller and the closed-loop rack solver `solve_rack`. Week 2: the 32 768-row operating dataset v1 is generated and checked (D25); it lives in `data/generated/` (not committed) and is explored in `notebooks/02_eda.ipynb` (D26). The global sensitivity study ranks the eight uncertain parameters at three operating points (D27; ranges and indices in `docs/assumptions.md`). Annual energy of policies A and B at three climates is simulated (D29; results below). **Week 2 signed off by owner (2026-12-19).** Week 3: the surrogate's splits, metrics and two baselines (0-D physics and ridge on 2nd-order polynomials) are in `src/dcct/surrogate/` (D31); they are the bar for the models of the following days, not candidates. Gradient boosting with a chiller hurdle follows (D32): the 5 % chiller power target is met on the random test split, not robust (MAPE 4.6 % on chiller-on rows, WAPE 1.6 %), while the monotone junction temperature misses its target (MAE 0.72 K against 0.3 K). Physics checks, SHAP and timings of the earlier candidates are in D35 and D37. **The final surrogate is chosen (D38) and was scored once on its test rows (D39): all eight acceptance targets pass** ([model card](MODEL_CARD.md)): the junction temperature and the coolant side are learned, and fan power, chiller power and cooling mode come from the solver's own functions on the predicted heat load, so their accuracy comes from the solver's equations and not from a model. On the test rows the mean junction temperature error against the Python solver is 0.0014 K with no false-safe row, and total power is within 0.0011 % on average. It does not extrapolate: the same recipe fitted on one GPU in series only is off by 1.4 K on average with two, with 262 false-safe rows of 14 178. It is faster than one solver process even one row at a time, but slower than the solver on 8 processes unless it is called in batches. **Week 3 signed off by owner (2026-12-27).** Week 4: the operational optimizer chooses the three set points on the surrogate and re-checks every choice with the solver; it passes V-OPT on 20 conditions (D40). Policy C, optimized every hour of the year, and the best fixed setting are compared with policies A and B (D41; [results](#results-policies-a-b-and-c)).

</details>

## Figures

<details>
<summary>Full figure list</summary>

- `reports/figures/cooling_power.svg`: electrical power of each cooling part in the design case, largest first (D49; `scripts/plot_readme_figures.py`; solved from `golden_rack_inputs` in `config/reference_rack.json`)
- `reports/figures/models_tried.svg`: mean T_j_max error of every surrogate model tried, on validation rows of the random split (D49; `scripts/plot_readme_figures.py`; data in `reports/surrogate_gbm_validation_v1.csv`, `surrogate_hybrid_validation_v1.csv`, `surrogate_mlp_validation_v1.csv` and `surrogate_checks_final_validation_v1.csv`)
- `reports/figures/digital_twin.webp` (and `digital_twin_still.webp`, for readers who turn motion off) and `energy_saving.svg`: the two drawings at the top; `cold_plate.webp`: the opened cold plate (D41, D44, D45; `scripts/plot_readme_figures.py`; data in `reports/readme_figure_data_v1.csv` and `reports/best_fixed_v1.csv`)
- `reports/figures/policy_comparison_w32.png` and `saving_split.png`: the two figures of the results section (D41; `scripts/plot_policy_results.py`; data in `reports/policy_c_v2.csv` and `reports/best_fixed_v1.csv`)
- `reports/figures/leakage_optimum.png`: total power against T_fws_set and what changes around the optimum (D42; `scripts/run_leakage_optimum.py`; data in `reports/leakage_optimum_v1.csv` and `reports/leakage_optimum_curves_v1.csv`)
- `reports/figures/plate_R_vs_flow.png`: plate resistances vs flow, with the vendor points (V10; `scripts/plot_plate_R_vs_flow.py`)
- `reports/figures/plate_R_design_v11.png`: plate resistance at the golden flow (base plate to coolant with three spreading measures, and the model's own definitions) vs the ~0.02 °C/W reference band (V11; `scripts/plot_v11_plate_total.py`)
- `reports/figures/chiller_sensitivity_v12.png`: chiller power fall per kelvin of setpoint vs outdoor air, with the 2–3 %/K band (V12; `scripts/plot_v12_chiller_sensitivity.py`)
- `reports/figures/pump_vs_system.png`: pump and system curves (V8; `scripts/plot_pump_system_curves.py`)
- `reports/figures/energy_flow_design.png`: golden rack heat balance and electrical cooling power (`scripts/golden_rack.py`)
- `reports/figures/sobol_total_order.png`: total-order Sobol indices of T_j_max, P_total and P_cool at three operating points (`scripts/run_sensitivity.py`; values in `reports/sobol_indices.csv`)
- `reports/figures/annual_inputs.png`: monthly outdoor temperature and room humidity of the three climates against the dataset range, and one week of the two workload profiles (`scripts/download_weather.py`)
- `reports/figures/annual_monthly_energy_v1.png`: monthly cooling energy by part and IT energy added above policy A, per climate and workload, one shared y-axis, with the three bars per month named under January (D29; `scripts/run_annual.py --reports`; data in `reports/annual_monthly_v1.csv`)
- `reports/figures/surrogate_parity_baselines.png`: junction temperature, solver against the 0-D physics and ridge baselines on four splits (random, T_amb ≥ 35 °C, u > 0.9, 2 GPUs in series), with the C1 false-safe points marked (constant σ̂ (validation RMSE); D31; `scripts/run_surrogate.py`; metrics in `reports/surrogate_metrics_v1.csv`)
- `reports/figures/surrogate_gbm.png`: the gradient-boosted surrogate on the same four splits: monotone and unconstrained junction temperature, and the per-mode chiller hurdle (constant σ̂ (validation RMSE); D32; `scripts/run_surrogate_gbm.py --test`; metrics in `reports/surrogate_gbm_test_v1.csv`)
- `reports/figures/surrogate_uncertainty.png`: per-point uncertainty of junction temperature on validation rows: nominal against observed coverage, and error and σ against distance to the training data, for a five-member MLP ensemble, a quantile GBM and one constant σ. Surrogate error against the solver only, not physics-model or hardware error (D34; `scripts/run_surrogate_uq.py`; metrics in `reports/surrogate_uq_validation_v1.csv`)
- `reports/figures/surrogate_uncertainty_no_amb.png`: the same three panels for the ensemble whose ridge base does not see T_amb (D36; `scripts/run_surrogate_uq.py --no-amb`; rules and verdicts in `reports/surrogate_uq_no_amb_rules_v1.csv`)
- `reports/figures/surrogate_physics_checks.png`: coolant energy-balance residual of the candidate surrogate and its junction-temperature residual against each input, validation rows (D35; `scripts/run_surrogate_checks.py`; values in `reports/surrogate_checks_validation_v1.csv`; timings in `reports/surrogate_timing_v1.csv`)
- `reports/figures/surrogate_shap.png`: SHAP values of junction temperature and total power over the sampling box (D35; values and solver check in `reports/surrogate_shap_v1.csv`)
- `reports/figures/surrogate_physics_checks_no_amb.png` and `surrogate_shap_no_amb.png`: the same two figures for the D37 candidate, whose T_j_max does not see T_amb (D37; values in `reports/surrogate_checks_no_amb_validation_v1.csv`, `surrogate_shap_no_amb_v1.csv` and `surrogate_timing_no_amb_v1.csv`). The D35 and D37 entries describe earlier candidates (commit a10da15 reproduces D37's)
- `reports/figures/surrogate_physics_checks_final.png` and `surrogate_shap_final.png`: the same two figures for the final surrogate (D38; `scripts/run_surrogate_checks.py`; values in `reports/surrogate_checks_final_validation_v1.csv`, `surrogate_shap_final_v1.csv`, `surrogate_slopes_final_v1.csv`, `surrogate_bands_final_v1.csv` and `surrogate_timing_final_v1.csv`)
- `reports/figures/surrogate_parity_final.png`: the final surrogate against the solver on the test rows of all four splits: junction temperature, total power and junction temperature error, with false-safe points marked (D39; `scripts/run_surrogate_test.py`; values in `reports/surrogate_test_final_v1.csv`)
- `reports/figures/vopt_gap.png`: the optimizer's power minus the best feasible point of a solver grid, per condition, in percent of total power and in watts (V-OPT; D40; `scripts/run_optimizer.py`; values in `reports/vopt_v1.csv`)
- Dataset EDA, written by [`notebooks/02_eda.ipynb`](notebooks/02_eda.ipynb):
  [input coverage](reports/figures/eda_coverage.png), [feasibility at W32 and W40](reports/figures/eda_feasibility.png), [cooling modes](reports/figures/eda_modes.png), [junction temperature](reports/figures/eda_junction_temperature.png), [cooling power](reports/figures/eda_cooling_power.png)

</details>

## Validation status

Each check of the model, and whether it passes.

<details>
<summary>Validation table</summary>

Detail, evidence and caveats are in `docs/validation.md`.

| ID | Check | Status |
|---|---|---|
| V1 | Shah–London limits | PASS |
| V2 | Spreading limits | PASS |
| V3 | ε-NTU limits | PASS |
| V4 | Golden case | PASS (0.1 %) |
| V5 | Energy closure | PASS |
| V6 | MATLAB vs Python | PASS: 1031 cases, worst scaled error 3.0e-12; CI job 3 by manual dispatch |
| V7 | Monotonicity | PASS, restated for pump speed (D23) |
| V8 | Affinity laws | PASS |
| V9 | Solver-tolerance independence | PASS |
| V10 | Plate curve vs published | REPORT: magnitude 1.3–2.2× the vendor figures; slope not comparable |
| V11 | Plate resistance vs ~0.02 °C/W | REPORT: 0.58–1.26× across all definitions at the golden flow, one below the factor-1.5 band; source not read, definition unknown |
| V12 | Chiller sensitivity vs 2–3 %/K | REPORT: 2.69 %/K at 7 °C / 35 °C (inside the rule), 3.47 %/K at 18 °C / 35 °C (above it: smaller lift) |
| V13 | Leakage coupling | PASS |
| V14 | FE/FV base-plate check (optional) | not implemented |
| V-OPT | Optimizer against a solver grid | PASS: 20 of 20 conditions verified by the solver, all below the best feasible grid point (D40) |
| Audit | Policy C, surrogate against solver | REPORT: all 105 120 hours checked; largest difference 5.3 W in P_total and 0.013 K in T_j_max; one hour was 0.0019 K over the 90 °C chip limit and was repaired after the result was seen (D41) |

</details>

## Sources

<details>
<summary>All sources</summary>

- Shah, R.K., London, A.L. (1978). *Laminar Flow Forced Convection in Ducts*. Advances in Heat Transfer, Suppl. 1. Academic Press. doi:10.1016/C2013-0-06152-X. Rectangular-duct f·Re, Nu_H1 and Hagenbach factor (E3, E10).
- Hausen, H. (1943). Darstellung des Wärmeüberganges in Rohren durch verallgemeinerte Potenzbeziehungen. *Z. VDI Beiheft Verfahrenstechnik* 4, 91–98. Thermal-entry correction (E4).
- Lee, P.-S., Garimella, S.V. (2006). Thermally developing flow and heat transfer in rectangular microchannels of different aspect ratios. *Int. J. Heat Mass Transfer* 49(17–18), 3060–3067. doi:10.1016/j.ijheatmasstransfer.2006.02.011. Upgrade option for E4.
- Lee, S., Song, S., Au, V., Moran, K.P. (1995). Constriction/spreading resistance model for electronics packaging. *Proc. ASME/JSME Thermal Engineering Joint Conference*, Maui, Vol. 4, 199–206. Spreading resistance (E7).
- Song, S., Lee, S., Au, V. (1994). Closed-form equation for thermal constriction/spreading resistances with variable resistance boundary condition. *Proc. IEPS Conference*, Atlanta, 111–121. Exact axisymmetric series (test oracle).
- Yovanovich, M.M., Culham, J.R., Teertstra, P. (1998). Analytical modeling of spreading resistance in flux tubes, half spaces, and compound disks. *IEEE Trans. CPMT-A* 21(1), 168–176. doi:10.1109/95.679046. Exact axisymmetric series (test oracle): Eqs. (12), (14) and (17) with κ = 1 give the source-area average; Eqs. (27)–(30) restate Lee's average and centroid formulas (E7), with the ±10 % claim on p. 173; eq. (43) gives the isoflux half-space average. Read in full by the owner.
- Zapater, M., Ayala, J.L., Moya, J.M., Vaidyanathan, K., Gross, K., Coskun, A.K. (2013). Leakage and temperature aware server control for improving energy efficiency in data centers. *Proc. DATE 2013*, 266–269. doi:10.7873/DATE.2013.067. Exponential leakage form, adapted.
- Bell, I.H., Wronski, J., Quoilin, S., Lemort, V. (2014). Pure and pseudo-pure fluid thermophysical property evaluation and the open-source thermophysical property library CoolProp. *Ind. Eng. Chem. Res.* 53(6), 2498–2508. doi:10.1021/ie4033999. Fluid property tables.
- Open Compute Project (2023). *OCP OAI System Liquid Cooling Guidelines*, 3 Mar 2023 update, §1.3 (1.25–2.0 L/min/kW, PG25 basis). <https://www.opencompute.org/documents/oai-system-liquid-cooling-guidelines-in-ocp-template-mar-3-2023-update-pdf>. Design flow ratio.
- IEC 60034-30-1:2014. *Rotating electrical machines – Part 30-1: Efficiency classes of line operated AC motors (IE code)* (IE3, 4-pole, 1.1 kW: 84.1 %). Read in its reproduction as Table 1 of ABB technical note 9AKK107319 EN 05-2018, <https://library.e.abb.com/public/db64d153e3c346938e18916e66fb1d0d/9AKK107319%20EN%2005-2018_20848_ABB_Technical_note_IEC_60034_30_1.pdf>; the standard itself was not consulted (its IE3 50 Hz table is Table 7 in the 2025 edition). Edition 2.0 (2025-12) lists no change to the IE3 tables; the 84.1 % row was not checked in either edition. Motor efficiency in η_mot (D18). Found by web search; not indexed by OpenAlex or alphaXiv.
- ASHRAE TC 9.9 liquid-cooling classes W17/W27/W32/W40/W45/W+ (5th-edition *Thermal Guidelines for Data Processing Environments* naming; the number is the maximum facility water supply temperature in °C). C3 limits (`constraints.w_class_limits_C`). **Checked only against secondary sources**: Upsite Technologies, "Major changes to ASHRAE's fifth edition of Thermal Guidelines, part 3: liquid cooling chapter updates", <https://www.upsite.com/blog/major-changes-to-ashraes-fifth-edition-of-thermal-guidelines-part-3-liquid-cooling-chapter-updates/>; ACHR News, "ASHRAE creates five categories for liquid-cooled datacom environments", <https://www.achrnews.com/articles/157208-ashrae-creates-five-categories-for-liquidcooled-datacom-environments-params-article-95132> (2011 W1–W5 ranges). The ASHRAE text itself was not read. Found by web search; not indexed by OpenAlex or alphaXiv.
- U.S. Department of Energy, Advanced Manufacturing Office (Nov 2012). *Adjustable Speed Drive Part-Load Efficiency*, Motor Systems Tip Sheet #11, DOE/GO-102012-3730, Table 1 (source Saftronics, Inc.). <https://www.energy.gov/sites/prod/files/2014/04/f15/motor_tip_sheet11.pdf>. VFD efficiency in η_mot (D18). Found by web search; not indexed by OpenAlex or alphaXiv.
- Sârbu, I., Borza, I. (1998). Energetic optimization of water pumping in distribution systems. *Periodica Polytechnica Mechanical Engineering*, 42(2), pp. 141–152. OpenAlex W2540507611. Low-speed pump-efficiency correction, which was declined and is cited only to size the limitation (D18). <https://pp.bme.hu/me/article/view/5462> (URL from OpenAlex). Eq. (8), η₂ = 1 − (1 − η₁)(n₁/n₂)^0.1, checked against the original (OCR text layer). Review C's form uses η₁ = eta_max = 0.65.
- Hydraulic Institute. ANSI/HI 9.6.3, *Rotodynamic Pumps – Guideline for Operating Regions*. The 70–120 % of BEP preferred operating region is taken from secondary web pages found by search: Wilo ("the Hydraulic Institute typically defines the POR as the flow rates between 70 to 120 percent of the BEP flow rate"); Pumps & Systems, "Pump Selection: Understanding Manufacturer Family Performance Charts, Part 1" (Feb 2026); WaterWorld (see decisions.md D18 Sources). Title and the 70–120 % statement checked 2026-12-08 in search excerpts; full articles and the standard not read.
- Pumps & Systems. Article at <https://www.pumpsandsystems.com/defining-optimal-centrifugal-pump-selection-operation> (title not shown on the fetched page): "target selections at around 85% of BEP". Basis for the V_BEP plausible range 1.0–1.25 × V_sp (assumptions.md). Found by web search; not indexed by OpenAlex or alphaXiv. Used only as a plausibility check for V_BEP (D18 item 5). Not indexed by OpenAlex or alphaXiv.
- Beeler, B. (14 Sep 2026) — "MSI XpertStation WS300 thermals: why a 1300 W GB300 does not throttle on a desk", *StorageReview*, <https://www.storagereview.com/review/msi-xpertstation-ws300-thermals-why-a-1300w-gb300-does-not-throttle-on-a-desk>. Data from MSI; article sponsored by MSI. Used for the V10 plate-curve comparison.
- Bizo, D. (12 Nov 2025). "Integrated cold plates will help realize free cooling" (V11). Uptime Intelligence Update 433 (Bizo, 12 Nov 2025), subscription only; not read. The ~0.02 °C/W value is second-hand and unverified; its definition (which resistances, flow, coolant reference) is unknown.
- Swinhoe, D. (31 Jul 2024). "Hot water, cold water", *Data Center Dynamics*, <https://www.datacenterdynamics.com/en/analysis/hot-water-cold-water/>. Johnson Controls' estimate of 2–3 % chiller power per 1 °C (V12). Read in full by the owner. Found by web search.
- Xu, T. (15 June 2005). *Best Practices for Energy Efficient Cleanrooms: Control of Chilled Water System*, LBNL-58635, Lawrence Berkeley National Laboratory, doi:10.2172/895795, <https://escholarship.org/uc/item/38k8w752>. Centrifugal chillers gain 1–2 % efficiency per degree of chilled-water supply temperature (V12). Read in full by the owner; "one degree" has no stated unit, °F inferred from its 40 vs 55 °F example, and it states an efficiency gain (≈ a power cut to first order). Author and year match OpenAlex (W1490803912).
- U.S. Department of Energy, Hospital Energy Alliance (Aug 2011). "Hospitals Benefit by Improving Inefficient Chiller Systems" (Chillers Fact Sheet), <https://www1.eere.energy.gov/buildings/publications/pdfs/alliances/hea_chillers.fs.pdf>. Chilled-water reset savings per °F (V12). The table is cited as: DOE Hospital Energy Alliance, Chillers Fact Sheet (Aug 2011), citing LBNL, 'Chiller Controls-related Energy Saving Opportunities' (Jan 2003); the LBNL 2003 report itself was not read. Fact sheet read. Found by web search; not indexed by OpenAlex.
- Van Geet, O., Sickinger, D. (revised July 2024). *Best Practices Guide for Energy-Efficient Data Center Design*, NREL for the U.S. DOE Federal Energy Management Program, <https://www.energy.gov/sites/default/files/2024-07/best-practice-guide-data-center-design.pdf>. Read (text extracted); §5.3.2 recommends a chilled-water supply of 55 °F or higher but gives no %/K figure (V12). Found by web search; OpenAlex and alphaXiv searches did not return it.
- Saltelli, A., Annoni, P., Azzini, I., Campolongo, F., Ratto, M., Tarantola, S. (2010). Variance based sensitivity analysis of model output. Design and estimator for the total sensitivity index. *Computer Physics Communications* 181(2), 259–270. doi:10.1016/j.cpc.2009.09.018. Sobol sampling design and estimators, as implemented in SALib (D27). Record checked in OpenAlex; text not read.
- Herman, J., Usher, W. (2017). SALib: An open-source Python library for Sensitivity Analysis. *Journal of Open Source Software* 2(9), 97. doi:10.21105/joss.00097. Record checked in OpenAlex.
- Price, D.C., Clark, M.A., Barsdell, B.R., Babich, R., Greenhill, L.J. (2015). Optimizing performance-per-watt on GPUs in high performance computing: temperature, frequency and voltage effects. *Computer Science – Research and Development* 31(4), 185–193. doi:10.1007/s00450-015-0300-5. Read as the preprint arXiv:1407.8116. NVIDIA K20 leakage fit, for scale on β and f_leak (the 0.031 /K and 0.10 values are our calculation from it; D27).
- De Vogeleer, K., Memmi, G., Jouvelot, P., Coelho, F. (2014). Modeling the temperature bias of power consumption for nanometer-scale CPUs in application processors. *Proc. SAMOS XIV*, 172–180. doi:10.1109/SAMOS.2014.6893209. Read as arXiv:1404.3381. Exponential leakage measured on 28 and 45 nm ARM processors (β range, D27).
- Lakshminarayanan, B., Pritzel, A., Blundell, C. (2017). Simple and scalable predictive uncertainty estimation using deep ensembles. *Advances in Neural Information Processing Systems* (NeurIPS). arXiv:1612.01474. Ensemble spread as uncertainty (D34, without the variance head and adversarial training). Page numbers not checked.
- Lundberg, S.M., Lee, S.-I. (2017). A unified approach to interpreting model predictions. *Advances in Neural Information Processing Systems* (NeurIPS). arXiv:1705.07874. SHAP values (D35, computed with the `shap` library's exact explainer). Record checked in OpenAlex and alphaXiv; page numbers not checked.
- Mitchell, M., Wu, S., Zaldivar, A., et al. (2019). Model cards for model reporting. *ACM Conference on Fairness, Accountability, and Transparency (FAccT)*. doi:10.1145/3287560.3287596. Format of `MODEL_CARD.md` (D35). Record checked in OpenAlex; page numbers not checked.
- Romano, Y., Patterson, E., Candès, E.J. (2019). Conformalized quantile regression. *Advances in Neural Information Processing Systems* (NeurIPS). arXiv:1905.03222. Split-conformal calibration of quantile intervals (D34 scales σ instead of the paper's additive correction). Page numbers not checked.
- Gneiting, T., Raftery, A.E. (2007). Strictly proper scoring rules, prediction, and estimation. *Journal of the American Statistical Association* 102(477), 359–378. doi:10.1198/016214506000001437. Interval score, eq. 43 (D36). Record checked in OpenAlex; the equation was read in the text extracted from the authors' copy, where the α symbols drop out.
- Lin, S., Lin, V., Kang, A., Wang, Y.P. (2025). Thermal performance of high thermal conductivity TIM for large advanced package through TTV measurement and FEM analysis approach. *IMAPSource Proceedings* 2025 (Symposium), 360–364. doi:10.4071/001c.147482. Measured Θ_JC (R_jc range, D27).
- Commission Regulation (EU) No 547/2012 of 25 June 2012, ecodesign requirements for water pumps, *OJ* L 165, 26.6.2012, p. 28. Read as the FAOLEX copy, <https://faolex.fao.org/docs/pdf/eur113548.pdf>. Minimum-efficiency formula (η_max range, D27). Found by web search; not indexed by OpenAlex or alphaXiv.
- Washington State Legislature, WAC 51-11C-403323, Table C403.3.2(3), presented there as a replica of ASHRAE 90.1 Table 6.8.1-3, <https://lawfilesext.leg.wa.gov/law/WACArchive/2024/htm/WAC%20%2051%20-%2011C%20CHAPTER/WAC%20%2051%20-%2011C-403323.htm>. Air-cooled chiller minimum full-load EER (η_II range, D27). ASHRAE 90.1 itself not read. Found by web search; not indexed by OpenAlex or alphaXiv.
- Air-Conditioning, Heating, and Refrigeration Institute (2015). *AHRI Standard 550/590 (I-P): Performance Rating of Water-chilling and Heat Pump Water-heating Packages Using the Vapor Compression Cycle*. Air-cooled rating point (Table 3: 44 °F leaving water, 95 °F entering air) and fan power in total input power (§C4.1.5.1), used for η_II (D27). Read via a third-party copy; the current 2023 edition was not read. Found by web search; not indexed by OpenAlex or alphaXiv.
- Kelvion, dry-cooler selection datasheet LF-PD203T4H-080Y06D (April 2023), <https://www.resale.de/images/161618957_g_rueckkuehler-lf-pd203t4h-080y06d_2023-04-dn100.pdf> (a reseller's copy). Fan power as a share of rated heat (D27). Found by web search; not indexed by OpenAlex or alphaXiv.
- Zippenfenig, P. (2023). *Open-Meteo.com Weather API* [software]. Zenodo. doi:10.5281/zenodo.7970649. Weather source: historical archive API (D28). Record checked in OpenAlex (W6931733936); the citation format is the one a web search reported for the Open-Meteo licence page (page not opened). Not indexed by alphaXiv.
- Hersbach, H., Bell, B., Berrisford, P., et al. (2020). The ERA5 global reanalysis. *Quarterly Journal of the Royal Meteorological Society*. doi:10.1002/qj.3803. The model behind the weather (D28). Record checked in OpenAlex (W3025949386); volume and pages were not in the record and are not given here; text not read.
- Smith, A., Lott, N., Vose, R. (2011). The Integrated Surface Database: Recent developments and partnerships. *Bulletin of the American Meteorological Society*. doi:10.1175/2011BAMS3015.1. Airport-station data used once to check ERA5 (D28). Record checked in OpenAlex (W1991808486); volume and pages not in the record; text not read.
- NOAA National Centers for Environmental Information, Global Hourly (ISD) through the Access Data Service, <https://www.ncei.noaa.gov/access/services/data/v1?dataset=global-hourly>, stations 72278023183 (Phoenix), 72403093738 (Washington Dulles) and 03969099999 (Dublin), temperature only, 2025. Used for the one-off ERA5 comparison (D28); the data ends about 25 Aug 2025. The service documentation was not read; the station names and coordinates it returned confirm the IDs. Not indexed by OpenAlex or alphaXiv.

</details>
