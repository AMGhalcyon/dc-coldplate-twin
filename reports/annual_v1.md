# Annual simulation, policies A and B (v1)

Model-estimated, under stated assumptions (SPEC §12); not a real-world saving.

Policy A (18 °C) is one run and does not depend on the W-class (no C3 hour under either), so it is shown once; the CSV keeps one row per class, the copy marked `repeat`.

| site | workload | policy | w_class | T_fws_set_C | hours | E_IT_MWh | E_cool_MWh | E_total_MWh | cost_usd | free_cooling_hours | T_j_max_C | hours_C1 | hours_C4 | hours_C5 | hours_C6 | hours_C7 | hours_C2_controlled | hours_C2_uncontrolled | hours_C3 | hours_any_controlled | hours_any_uncontrolled | pPUE_cool_mean_hourly | pPUE_cool_annual_energy | V_tcs_lpm_mean | V_tcs_lpm_min | V_tcs_lpm_max | s_tcs_mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ashburn | inference | A | — | 18 | 8760 | 736.5 | 64.45 | 800.9 | 6.408e+04 | 3878 | 67.29 | 0 | 0 | 0 | 0 | 0 | 823 | 1579 | 0 | 823 | 1579 | 1.084 | 1.088 | 174.1 | 173.4 | 174.8 | 0.76 |
| ashburn | inference | B | W32 | 30 | 8760 | 751.3 | 21.77 | 773.1 | 6.185e+04 | 7291 | 79.77 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.028 | 1.029 | 178.3 | 177.8 | 178.8 | 0.76 |
| ashburn | inference | B | W40 | 38 | 8760 | 762.7 | 13.29 | 776 | 6.208e+04 | 8585 | 88.25 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.018 | 1.017 | 180.6 | 180.2 | 180.9 | 0.76 |
| ashburn | training | A | — | 18 | 8760 | 938.1 | 72.75 | 1011 | 8.087e+04 | 3557 | 69.7 | 0 | 0 | 0 | 0 | 0 | 0 | 1381 | 0 | 0 | 1381 | 1.078 | 1.078 | 174.7 | 174.2 | 175 | 0.76 |
| ashburn | training | B | W32 | 30 | 8760 | 954.9 | 24.11 | 979 | 7.832e+04 | 6948 | 82.19 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.025 | 1.025 | 178.7 | 178.4 | 178.9 | 0.76 |
| ashburn | training | B | W40 | 38 | 8760 | 967.8 | 13.94 | 981.8 | 7.854e+04 | 8574 | 90.68 | 370 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 370 | 370 | 1.014 | 1.014 | 180.9 | 180.6 | 181 | 0.76 |
| dublin | inference | A | — | 18 | 8760 | 736.5 | 34.43 | 770.9 | 6.167e+04 | 5281 | 67.29 | 0 | 0 | 0 | 0 | 0 | 1 | 1 | 0 | 1 | 1 | 1.045 | 1.047 | 174.1 | 173.4 | 174.8 | 0.76 |
| dublin | inference | B | W32 | 30 | 8760 | 751.3 | 12.74 | 764.1 | 6.113e+04 | 8728 | 79.77 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.017 | 1.017 | 178.3 | 177.8 | 178.8 | 0.76 |
| dublin | inference | B | W40 | 38 | 8760 | 762.7 | 11.41 | 774.1 | 6.193e+04 | 8760 | 88.25 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.016 | 1.015 | 180.6 | 180.2 | 180.9 | 0.76 |
| dublin | training | A | — | 18 | 8760 | 938.1 | 39.97 | 978.1 | 7.825e+04 | 4477 | 69.7 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.043 | 1.043 | 174.7 | 174.2 | 175 | 0.76 |
| dublin | training | B | W32 | 30 | 8760 | 954.9 | 13.58 | 968.5 | 7.748e+04 | 8723 | 82.19 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.014 | 1.014 | 178.7 | 178.4 | 178.9 | 0.76 |
| dublin | training | B | W40 | 38 | 8760 | 967.8 | 11.71 | 979.5 | 7.836e+04 | 8760 | 90.68 | 370 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 370 | 370 | 1.012 | 1.012 | 180.9 | 180.6 | 181 | 0.76 |
| phoenix | inference | A | — | 18 | 8760 | 736.5 | 118.8 | 855.3 | 6.842e+04 | 1412 | 67.29 | 0 | 0 | 0 | 0 | 0 | 288 | 409 | 0 | 288 | 409 | 1.155 | 1.161 | 174.1 | 173.4 | 174.8 | 0.76 |
| phoenix | inference | B | W32 | 30 | 8760 | 751.3 | 56.23 | 807.6 | 6.46e+04 | 4426 | 79.77 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.071 | 1.075 | 178.3 | 177.8 | 178.8 | 0.76 |
| phoenix | inference | B | W40 | 38 | 8760 | 762.7 | 27.91 | 790.6 | 6.325e+04 | 6690 | 88.25 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.035 | 1.037 | 180.6 | 180.2 | 180.9 | 0.76 |
| phoenix | training | A | — | 18 | 8760 | 938.1 | 139.1 | 1077 | 8.618e+04 | 989 | 69.7 | 0 | 0 | 0 | 0 | 0 | 0 | 284 | 0 | 0 | 284 | 1.148 | 1.148 | 174.7 | 174.2 | 175 | 0.76 |
| phoenix | training | B | W32 | 30 | 8760 | 954.9 | 62.04 | 1017 | 8.135e+04 | 4142 | 82.19 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.065 | 1.065 | 178.7 | 178.4 | 178.9 | 0.76 |
| phoenix | training | B | W40 | 38 | 8760 | 967.8 | 30.51 | 998.3 | 7.987e+04 | 6339 | 90.68 | 370 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 370 | 370 | 1.032 | 1.032 | 180.9 | 180.6 | 181 | 0.76 |

## Findings (model-estimated)

### 1. W32 against W40: cooling saved against leakage added (H2)

| site | workload | dE_IT_A_to_W32_MWh | dE_IT_A_to_W40_MWh | dE_IT_W32_to_W40_MWh | dE_cool_W32_to_W40_MWh | dE_total_W32_to_W40_MWh | dE_total_W32_to_W40_pct | free_cooling_hours_W32 | lower_total |
|---|---|---|---|---|---|---|---|---|---|
| ashburn | inference | 14.84 | 26.24 | 11.39 | -8.479 | 2.915 | 0.3771 | 7291 | W32 |
| ashburn | training | 16.8 | 29.73 | 12.93 | -10.17 | 2.759 | 0.2819 | 6948 | W32 |
| dublin | inference | 14.84 | 26.24 | 11.39 | -1.337 | 10.06 | 1.316 | 8728 | W32 |
| dublin | training | 16.8 | 29.73 | 12.93 | -1.872 | 11.06 | 1.142 | 8723 | W32 |
| phoenix | inference | 14.84 | 26.24 | 11.39 | -28.33 | -16.93 | -2.097 | 4426 | W40 |
| phoenix | training | 16.8 | 29.73 | 12.93 | -31.52 | -18.59 | -1.828 | 4142 | W40 |

- **Leakage, inference:** E_IT rises +14.8 MWh (+2.0 %) from A to B_W32 and +26.2 MWh (+3.6 %) from A to B_W40; the step W32 to W40 alone is +11.4 MWh, the same at every site.
- **Leakage, training:** E_IT rises +16.8 MWh (+1.8 %) from A to B_W32 and +29.7 MWh (+3.2 %) from A to B_W40; the step W32 to W40 alone is +12.9 MWh, the same at every site.
- **Net W32 to W40, training:** dublin +11.1 MWh (+1.1 %); ashburn +2.8 MWh (+0.3 %); phoenix -18.6 MWh (-1.8 %). A positive value means W40 uses more in total.
- **Where it is cool, W40 has little cooling left to save:** at dublin B_W32 already free-cools 8723 of 8760 h and uses 13.6 MWh of cooling, so W40 saves at most that (1.9 MWh), less than the 12.9 MWh of leakage it adds on the IT side. Where the chiller still runs at W32 the saving is larger (table above).

### 2. pPUE alone would pick the wrong set point

pPUE_cool = (E_IT + E_cool) / E_IT. The leakage that a warmer set point adds is part of E_IT, so it sits in the denominator: pPUE can fall while the total energy rises. B_W32 against B_W40 (annual-energy pPUE): the two measures disagree in 4 of 6 cases.
  - ashburn inference: pPUE favours W40 (1.017 against 1.029), but W32 uses 2.9 MWh less in total.
  - ashburn training: pPUE favours W40 (1.014 against 1.025), but W32 uses 2.8 MWh less in total.
  - dublin inference: pPUE favours W40 (1.015 against 1.017), but W32 uses 10.1 MWh less in total.
  - dublin training: pPUE favours W40 (1.012 against 1.014), but W32 uses 11.1 MWh less in total.

### 3. T_j,max and E_IT do not depend on the site; C1 at W40

- Largest difference between sites: T_j,max 0 K, E_IT 0 MWh. The plant holds the facility-water supply at the set point (T_fws_sup = T_fws_set: CDU bypass and chiller trim, D20), so the weather reaches the cooling power but not the chips.
- **C1, B_W40 training:** 370 h at ashburn, 370 h at dublin, 370 h at phoenix (4.2 % of the year); T_j,max up to 90.68 °C. These are exactly the hours with u ≥ 0.986 (the top of the training profile), so C1 is a load effect, not a weather effect. SPEC's zero-violation rule applies to policy C only; here C1 is a result.

### 4. C2 binds only in policy A; controlled: only at low load, uncontrolled: at all loads

- **Controlled humidity, hours:** ashburn: inference 823, training 0; dublin: inference 1, training 0; phoenix: inference 288, training 0.
- In those C2 hours the mean load is u = 0.49 (at most 0.65) against 0.68 over the year in the same runs. At low load the CDU approach T_tcs_sup − T_fws_set shrinks (1.6 K at u ≤ 0.5, 3.0 K at u > 0.9), so T_tcs_sup falls toward the room dew point + 2 K.
- **Uncontrolled humidity, hours:** ashburn: inference 1579, training 1381; dublin: inference 1, training 0; phoenix: inference 409, training 284. The room dew point is not capped, so these hours are not tied to low load: they span u = 0.40 to 1.00.
- Policy B has 0 C2 hours (controlled) and 0 (uncontrolled).

### 5. Phoenix with T_amb +0.9 K (ERA5 cold bias, D28)

- Annual cooling energy rises by 4.5 to 8.6 % (all set points and workloads); the IT energy does not move, as the weather does not reach the chips.
- **inference:** saving A − B_W32 in cooling energy 62.5 → 64.1 MWh (+2.4 %), in total energy 47.7 → 49.2 MWh (+3.2 %); order of the set points by total energy B_W40 < B_W32 < A without and with the shift: unchanged.
- **training:** saving A − B_W32 in cooling energy 77.1 → 79.1 MWh (+2.6 %), in total energy 60.3 → 62.3 MWh (+3.3 %); order of the set points by total energy B_W40 < B_W32 < A without and with the shift: unchanged.

### 6. Leakage sensitivity of the W32 against W40 ranking (training workload)

One leakage parameter at a time moved to the top and to the bottom of its range (D27); everything else at its default. `diff` is the higher set point minus the lower one, so a negative value means the higher set point uses less.

| variant | site | E_total_B_W32_MWh | E_total_B_W40_MWh | diff_MWh | diff_pct | T_j_max_B_W40_C | hours_C1_B_W40 | lower_total | flips |
|---|---|---|---|---|---|---|---|---|---|
| default | ashburn | 979 | 981.8 | 2.759 | 0.2819 | 90.68 | 370 | B_W32 | False |
| beta_perK=0.01 | ashburn | 981 | 981.5 | 0.4791 | 0.04883 | 90.58 | 340 | B_W32 | False |
| beta_perK=0.03 | ashburn | 960 | 984.9 | 24.9 | 2.594 | 91.91 | 711 | B_W32 | False |
| f_leak=0.05 | ashburn | 977.8 | 971.6 | -6.192 | -0.6332 | 90.31 | 273 | B_W40 | True |
| f_leak=0.20 | ashburn | 979.6 | 987.4 | 7.721 | 0.7882 | 90.89 | 447 | B_W32 | False |
| default | dublin | 968.5 | 979.5 | 11.06 | 1.142 | 90.68 | 370 | B_W32 | False |
| beta_perK=0.01 | dublin | 970.5 | 979.3 | 8.8 | 0.9068 | 90.58 | 340 | B_W32 | False |
| beta_perK=0.03 | dublin | 949.7 | 982.7 | 33.03 | 3.478 | 91.91 | 711 | B_W32 | False |
| f_leak=0.05 | dublin | 967.3 | 969.5 | 2.144 | 0.2217 | 90.31 | 273 | B_W32 | False |
| f_leak=0.20 | dublin | 969.1 | 985.1 | 16.01 | 1.652 | 90.89 | 447 | B_W32 | False |
| default | phoenix | 1017 | 998.3 | -18.59 | -1.828 | 90.68 | 370 | B_W40 | False |
| beta_perK=0.01 | phoenix | 1019 | 998.1 | -20.93 | -2.054 | 90.58 | 340 | B_W40 | False |
| beta_perK=0.03 | phoenix | 997.4 | 1002 | 4.119 | 0.4129 | 91.91 | 711 | B_W32 | True |
| f_leak=0.05 | phoenix | 1016 | 988.1 | -27.62 | -2.72 | 90.31 | 273 | B_W40 | False |
| f_leak=0.20 | phoenix | 1018 | 1004 | -13.58 | -1.335 | 90.89 | 447 | B_W40 | False |

- Rankings that flip against the default: ashburn f_leak=0.05 (B_W40 lower); phoenix beta_perK=0.03 (B_W32 lower).
- **Lower total energy, by site:** ashburn: B_W32 lower under default, beta_perK=0.01, beta_perK=0.03, f_leak=0.20; B_W40 lower under f_leak=0.05. dublin: B_W32 lower under default, beta_perK=0.01, beta_perK=0.03, f_leak=0.05, f_leak=0.20. phoenix: B_W32 lower under beta_perK=0.03; B_W40 lower under default, beta_perK=0.01, f_leak=0.05, f_leak=0.20.
- Same set point wins in every variant: dublin. The winner depends on the leakage parameters: ashburn, phoenix.

### 7. Chiller hours and chiller energy (H1)

A chiller hour is any hour not in free-cooling mode (partial or chiller). Phoenix is listed but is not part of H1.

| site | workload | setpoint | chiller_hours | chiller_MWh | chiller_hours_vs_A_pct | chiller_MWh_vs_A_pct |
|---|---|---|---|---|---|---|
| ashburn | inference | A | 4882 | 43.21 | 0 | 0 |
| ashburn | inference | B_W32 | 1469 | 3.898 | -69.91 | -90.98 |
| ashburn | inference | B_W40 | 175 | 0.1449 | -96.42 | -99.66 |
| ashburn | training | A | 5203 | 47.6 | 0 | 0 |
| ashburn | training | B_W32 | 1812 | 4.32 | -65.17 | -90.92 |
| ashburn | training | B_W40 | 186 | 0.15 | -96.43 | -99.68 |
| dublin | inference | A | 3479 | 8.825 | 0 | 0 |
| dublin | inference | B_W32 | 32 | 0.02133 | -99.08 | -99.76 |
| dublin | inference | B_W40 | 0 | 0 | -100 | -100 |
| dublin | training | A | 4283 | 10.89 | 0 | 0 |
| dublin | training | B_W32 | 37 | 0.02186 | -99.14 | -99.8 |
| dublin | training | B_W40 | 0 | 0 | -100 | -100 |
| phoenix | inference | A | 7348 | 99.09 | 0 | 0 |
| phoenix | inference | B_W32 | 4334 | 34.57 | -41.02 | -65.11 |
| phoenix | inference | B_W40 | 2070 | 8.331 | -71.83 | -91.59 |
| phoenix | training | A | 7771 | 116.1 | 0 | 0 |
| phoenix | training | B_W32 | 4618 | 37.34 | -40.57 | -67.83 |
| phoenix | training | B_W40 | 2421 | 9.11 | -68.85 | -92.15 |

- **H1 as written in SPEC:** "warm-water operation (W32/W40) removes most chiller hours in Dublin and Ashburn". Read as: more than 50 % of policy A's chiller hours removed. It holds in 8 of 8 cases (Dublin and Ashburn, both workloads, B_W32 and B_W40).
