# Annual simulation, policy C (v2)

Model-estimated, under stated assumptions (SPEC §12); not a real-world saving. C2 is evaluated from the room dew point (the outdoor dew point, D28), not from RH_room.

## The result under the rule fixed before the run

Under that rule (D40: at most 6 margin steps), 105,119 of 105,120 hours were verified; one was 0.0019 K over (C1), and the owner raised the cap from 6 to 8 for that hour after seeing the result (D41). Only then does every hour meet every limit.

| site | workload | w_class | time_local | search | status | z | T_fws_set | s_tcs | V_fws_frac | T_j_max | P_total_W |
|---|---|---|---|---|---|---|---|---|---|---|---|
| phoenix | inference | W40 | 2025-08-30 21:00:00 | old | not_verified | 4.645 | 40.0000 | 0.414871 | 0.401160 | 90.0019 | 90881.989 |
| phoenix | inference | W40 | 2025-08-30 21:00:00 | new | verified | 5.645 | 40.0000 | 0.414915 | 0.401194 | 89.9998 | 90881.990 |

## Annual table

| site | workload | policy | w_class | T_fws_set_C | hours | E_IT_MWh | E_cool_MWh | E_total_MWh | cost_usd | free_cooling_hours | T_j_max_C | hours_C1 | hours_C4 | hours_C5 | hours_C6 | hours_C7 | hours_C2_uncontrolled | hours_C3 | hours_any_uncontrolled | pPUE_cool_mean_hourly | pPUE_cool_annual_energy | V_tcs_lpm_mean | V_tcs_lpm_min | V_tcs_lpm_max | s_tcs_mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ashburn | inference | A | — | 18 | 8760 | 736.5 | 64.45 | 800.9 | 6.408e+04 | 3878 | 67.29 | 0 | 0 | 0 | 0 | 0 | 1579 | 0 | 1579 | 1.084 | 1.088 | 174.1 | 173.4 | 174.8 | 0.76 |
| ashburn | inference | B | W32 | 30 | 8760 | 751.3 | 21.77 | 773.1 | 6.185e+04 | 7291 | 79.77 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.028 | 1.029 | 178.3 | 177.8 | 178.8 | 0.76 |
| ashburn | inference | B | W40 | 38 | 8760 | 762.7 | 13.29 | 776 | 6.208e+04 | 8585 | 88.25 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.018 | 1.017 | 180.6 | 180.2 | 180.9 | 0.76 |
| ashburn | inference | C | W32 | 22.91 | 8760 | 749 | 9.963 | 759 | 6.072e+04 | 8265 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.012 | 1.013 | 123.7 | 93.06 | 149.8 | 0.5435 |
| ashburn | inference | C | W40 | 23.69 | 8760 | 749.1 | 8.459 | 757.6 | 6.061e+04 | 8710 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.011 | 1.011 | 127.4 | 100 | 206 | 0.5582 |
| ashburn | training | A | — | 18 | 8760 | 938.1 | 72.75 | 1011 | 8.087e+04 | 3557 | 69.7 | 0 | 0 | 0 | 0 | 0 | 1381 | 0 | 1381 | 1.078 | 1.078 | 174.7 | 174.2 | 175 | 0.76 |
| ashburn | training | B | W32 | 30 | 8760 | 954.9 | 24.11 | 979 | 7.832e+04 | 6948 | 82.19 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.025 | 1.025 | 178.7 | 178.4 | 178.9 | 0.76 |
| ashburn | training | B | W40 | 38 | 8760 | 967.8 | 13.94 | 981.8 | 7.854e+04 | 8574 | 90.68 | 370 | 0 | 0 | 0 | 0 | 0 | 0 | 370 | 1.014 | 1.014 | 180.9 | 180.6 | 181 | 0.76 |
| ashburn | training | C | W32 | 23.84 | 8760 | 953 | 12.97 | 966 | 7.728e+04 | 8205 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.014 | 1.014 | 139.4 | 100.1 | 163.2 | 0.6052 |
| ashburn | training | C | W40 | 24.77 | 8760 | 953.2 | 11.29 | 964.5 | 7.716e+04 | 8701 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.012 | 1.012 | 143.6 | 127.1 | 223 | 0.6219 |
| dublin | inference | A | — | 18 | 8760 | 736.5 | 34.43 | 770.9 | 6.167e+04 | 5281 | 67.29 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 1.045 | 1.047 | 174.1 | 173.4 | 174.8 | 0.76 |
| dublin | inference | B | W32 | 30 | 8760 | 751.3 | 12.74 | 764.1 | 6.113e+04 | 8728 | 79.77 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.017 | 1.017 | 178.3 | 177.8 | 178.8 | 0.76 |
| dublin | inference | B | W40 | 38 | 8760 | 762.7 | 11.41 | 774.1 | 6.193e+04 | 8760 | 88.25 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.016 | 1.015 | 180.6 | 180.2 | 180.9 | 0.76 |
| dublin | inference | C | W32 | 19.99 | 8760 | 744.5 | 7.908 | 752.4 | 6.019e+04 | 8760 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.01 | 1.011 | 123.6 | 100 | 149.8 | 0.5463 |
| dublin | inference | C | W40 | 20.02 | 8760 | 744.5 | 7.901 | 752.4 | 6.019e+04 | 8760 | 89.99 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.01 | 1.011 | 123.8 | 100 | 150.4 | 0.5469 |
| dublin | training | A | — | 18 | 8760 | 938.1 | 39.97 | 978.1 | 7.825e+04 | 4477 | 69.7 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.043 | 1.043 | 174.7 | 174.2 | 175 | 0.76 |
| dublin | training | B | W32 | 30 | 8760 | 954.9 | 13.58 | 968.5 | 7.748e+04 | 8723 | 82.19 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.014 | 1.014 | 178.7 | 178.4 | 178.9 | 0.76 |
| dublin | training | B | W40 | 38 | 8760 | 967.8 | 11.71 | 979.5 | 7.836e+04 | 8760 | 90.68 | 370 | 0 | 0 | 0 | 0 | 0 | 0 | 370 | 1.012 | 1.012 | 180.9 | 180.6 | 181 | 0.76 |
| dublin | training | C | W32 | 21.2 | 8760 | 948.4 | 10.7 | 959.1 | 7.672e+04 | 8760 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.011 | 1.011 | 139.2 | 125.9 | 151.1 | 0.6072 |
| dublin | training | C | W40 | 21.24 | 8760 | 948.4 | 10.69 | 959 | 7.672e+04 | 8760 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.011 | 1.011 | 139.4 | 125.8 | 163.2 | 0.6079 |
| phoenix | inference | A | — | 18 | 8760 | 736.5 | 118.8 | 855.3 | 6.842e+04 | 1412 | 67.29 | 0 | 0 | 0 | 0 | 0 | 409 | 0 | 409 | 1.155 | 1.161 | 174.1 | 173.4 | 174.8 | 0.76 |
| phoenix | inference | B | W32 | 30 | 8760 | 751.3 | 56.23 | 807.6 | 6.46e+04 | 4426 | 79.77 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.071 | 1.075 | 178.3 | 177.8 | 178.8 | 0.76 |
| phoenix | inference | B | W40 | 38 | 8760 | 762.7 | 27.91 | 790.6 | 6.325e+04 | 6690 | 88.25 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.035 | 1.037 | 180.6 | 180.2 | 180.9 | 0.76 |
| phoenix | inference | C | W32 | 27.85 | 8760 | 758.4 | 27.23 | 785.7 | 6.285e+04 | 5840 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.033 | 1.036 | 119 | 87.83 | 166.1 | 0.5177 |
| phoenix | inference | C | W40 | 30.91 | 8760 | 759.3 | 16.66 | 776 | 6.208e+04 | 7477 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.02 | 1.022 | 132.2 | 88.11 | 223.9 | 0.57 |
| phoenix | training | A | — | 18 | 8760 | 938.1 | 139.1 | 1077 | 8.618e+04 | 989 | 69.7 | 0 | 0 | 0 | 0 | 0 | 284 | 0 | 284 | 1.148 | 1.148 | 174.7 | 174.2 | 175 | 0.76 |
| phoenix | training | B | W32 | 30 | 8760 | 954.9 | 62.04 | 1017 | 8.135e+04 | 4142 | 82.19 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.065 | 1.065 | 178.7 | 178.4 | 178.9 | 0.76 |
| phoenix | training | B | W40 | 38 | 8760 | 967.8 | 30.51 | 998.3 | 7.987e+04 | 6339 | 90.68 | 370 | 0 | 0 | 0 | 0 | 0 | 0 | 370 | 1.032 | 1.032 | 180.9 | 180.6 | 181 | 0.76 |
| phoenix | training | C | W32 | 28.76 | 8760 | 963.4 | 32.38 | 995.8 | 7.966e+04 | 5479 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.033 | 1.034 | 136.5 | 98.94 | 223.4 | 0.5869 |
| phoenix | training | C | W40 | 32.17 | 8760 | 963.9 | 22.28 | 986.1 | 7.889e+04 | 7040 | 90 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.023 | 1.023 | 154.3 | 113.7 | 234.6 | 0.6572 |

## Savings of the optimized policy

| site | workload | w_class | baseline | E_total_C_MWh | E_total_baseline_MWh | saving_MWh | saving_pct | saving_usd | baseline_hours_over_a_limit | baseline_hours_C1 | baseline_hours_C2 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ashburn | inference | W32 | A | 759 | 800.9 | 41.94 | 5.236 | 3355 | 1579 | 0 | 1579 |
| ashburn | inference | W32 | B | 759 | 773.1 | 14.09 | 1.823 | 1127 | 0 | 0 | 0 |
| ashburn | inference | W40 | A | 757.6 | 800.9 | 43.33 | 5.411 | 3467 | 1579 | 0 | 1579 |
| ashburn | inference | W40 | B | 757.6 | 776 | 18.4 | 2.371 | 1472 | 0 | 0 | 0 |
| ashburn | training | W32 | A | 966 | 1011 | 44.86 | 4.438 | 3589 | 1381 | 0 | 1381 |
| ashburn | training | W32 | B | 966 | 979 | 13.01 | 1.329 | 1041 | 0 | 0 | 0 |
| ashburn | training | W40 | A | 964.5 | 1011 | 46.38 | 4.588 | 3710 | 1381 | 0 | 1381 |
| ashburn | training | W40 | B | 964.5 | 981.8 | 17.29 | 1.761 | 1383 | 370 | 370 | 0 |
| dublin | inference | W32 | A | 752.4 | 770.9 | 18.52 | 2.402 | 1481 | 1 | 0 | 1 |
| dublin | inference | W32 | B | 752.4 | 764.1 | 11.67 | 1.527 | 933.7 | 0 | 0 | 0 |
| dublin | inference | W40 | A | 752.4 | 770.9 | 18.52 | 2.403 | 1482 | 1 | 0 | 1 |
| dublin | inference | W40 | B | 752.4 | 774.1 | 21.73 | 2.807 | 1739 | 0 | 0 | 0 |
| dublin | training | W32 | A | 959.1 | 978.1 | 19.01 | 1.944 | 1521 | 0 | 0 | 0 |
| dublin | training | W32 | B | 959.1 | 968.5 | 9.421 | 0.9728 | 753.7 | 0 | 0 | 0 |
| dublin | training | W40 | A | 959 | 978.1 | 19.02 | 1.944 | 1521 | 0 | 0 | 0 |
| dublin | training | W40 | B | 959 | 979.5 | 20.49 | 2.092 | 1639 | 370 | 370 | 0 |
| phoenix | inference | W32 | A | 785.7 | 855.3 | 69.59 | 8.136 | 5567 | 409 | 0 | 409 |
| phoenix | inference | W32 | B | 785.7 | 807.6 | 21.88 | 2.71 | 1751 | 0 | 0 | 0 |
| phoenix | inference | W40 | A | 776 | 855.3 | 79.26 | 9.267 | 6341 | 409 | 0 | 409 |
| phoenix | inference | W40 | B | 776 | 790.6 | 14.62 | 1.849 | 1170 | 0 | 0 | 0 |
| phoenix | training | W32 | A | 995.8 | 1077 | 81.4 | 7.556 | 6512 | 284 | 0 | 284 |
| phoenix | training | W32 | B | 995.8 | 1017 | 21.14 | 2.079 | 1691 | 0 | 0 | 0 |
| phoenix | training | W40 | A | 986.1 | 1077 | 91.05 | 8.453 | 7284 | 284 | 0 | 284 |
| phoenix | training | W40 | B | 986.1 | 998.3 | 12.2 | 1.222 | 976 | 370 | 370 | 0 |

After the repair above, C has no hour over any limit. The fixed policies below do, so a saving against them compares with a policy that does not meet the same limits:

- A, ashburn inference: C1 0 h, C2 1579 h
- A, ashburn training: C1 0 h, C2 1381 h
- B W40, ashburn training: C1 370 h, C2 0 h
- A, dublin inference: C1 0 h, C2 1 h
- B W40, dublin training: C1 370 h, C2 0 h
- A, phoenix inference: C1 0 h, C2 409 h
- A, phoenix training: C1 0 h, C2 284 h
- B W40, phoenix training: C1 370 h, C2 0 h

## Chiller hours and chiller energy

| site | workload | setpoint | chiller_hours | chiller_MWh | chiller_hours_vs_A_pct | chiller_MWh_vs_A_pct |
|---|---|---|---|---|---|---|
| ashburn | inference | A | 4882 | 43.21 | 0 | 0 |
| ashburn | inference | B_W32 | 1469 | 3.898 | -69.91 | -90.98 |
| ashburn | inference | B_W40 | 175 | 0.1449 | -96.42 | -99.66 |
| ashburn | inference | C_W32 | 495 | 0.6716 | -89.86 | -98.45 |
| ashburn | inference | C_W40 | 50 | 0.03333 | -98.98 | -99.92 |
| ashburn | training | A | 5203 | 47.6 | 0 | 0 |
| ashburn | training | B_W32 | 1812 | 4.32 | -65.17 | -90.92 |
| ashburn | training | B_W40 | 186 | 0.15 | -96.43 | -99.68 |
| ashburn | training | C_W32 | 555 | 0.7247 | -89.33 | -98.48 |
| ashburn | training | C_W40 | 59 | 0.04395 | -98.87 | -99.91 |
| dublin | inference | A | 3479 | 8.825 | 0 | 0 |
| dublin | inference | B_W32 | 32 | 0.02133 | -99.08 | -99.76 |
| dublin | inference | B_W40 | 0 | 0 | -100 | -100 |
| dublin | inference | C_W32 | 0 | 0 | -100 | -100 |
| dublin | inference | C_W40 | 0 | 0 | -100 | -100 |
| dublin | training | A | 4283 | 10.89 | 0 | 0 |
| dublin | training | B_W32 | 37 | 0.02186 | -99.14 | -99.8 |
| dublin | training | B_W40 | 0 | 0 | -100 | -100 |
| dublin | training | C_W32 | 0 | 0 | -100 | -100 |
| dublin | training | C_W40 | 0 | 0 | -100 | -100 |
| phoenix | inference | A | 7348 | 99.09 | 0 | 0 |
| phoenix | inference | B_W32 | 4334 | 34.57 | -41.02 | -65.11 |
| phoenix | inference | B_W40 | 2070 | 8.331 | -71.83 | -91.59 |
| phoenix | inference | C_W32 | 2920 | 11.8 | -60.26 | -88.1 |
| phoenix | inference | C_W40 | 1283 | 3.762 | -82.54 | -96.2 |
| phoenix | training | A | 7771 | 116.1 | 0 | 0 |
| phoenix | training | B_W32 | 4618 | 37.34 | -40.57 | -67.83 |
| phoenix | training | B_W40 | 2421 | 9.11 | -68.85 | -92.15 |
| phoenix | training | C_W32 | 3281 | 13.66 | -57.78 | -88.23 |
| phoenix | training | C_W40 | 1720 | 4.587 | -77.87 | -96.05 |

H3 (SPEC §16): at Phoenix, C uses less total energy than B of the same class in 4 of 4 cases. Saving of C: inference W32 +21.9 MWh (+2.71 %); inference W40 +14.6 MWh (+1.85 %); training W32 +21.1 MWh (+2.08 %); training W40 +12.2 MWh (+1.22 %). SPEC sets no threshold for "measurable", so the numbers are given without one.

## Surrogate against solver, every hour (SPEC §12 asks for 5 %)

| quantity | hours | n | mean | p50_abs | p95_abs | p99_abs | max_abs |
|---|---|---|---|---|---|---|---|
| P_total_W | T_amb inside | 104840 | 0.2741 | 0.5224 | 1.395 | 2.294 | 5.298 |
| P_total_W | T_amb outside | 280 | 0.2248 | 0.4869 | 2.079 | 3.795 | 5.335 |
| T_j_max | T_amb inside | 104840 | 0.0009209 | 0.001193 | 0.003519 | 0.00423 | 0.01289 |
| T_j_max | T_amb outside | 280 | -0.0007255 | 0.002191 | 0.003689 | 0.00468 | 0.007765 |
| T_tcs_sup | T_amb inside | 104840 | 0.001867 | 0.003502 | 0.006801 | 0.01107 | 0.01845 |
| T_tcs_sup | T_amb outside | 280 | -0.001128 | 0.002907 | 0.01151 | 0.01369 | 0.01568 |
| T_tcs_ret | T_amb inside | 104840 | 0.001502 | 0.003021 | 0.006066 | 0.01109 | 0.01928 |
| T_tcs_ret | T_amb outside | 280 | -0.003336 | 0.001723 | 0.01171 | 0.01461 | 0.01925 |
| V_tcs_lpm | T_amb inside | 104840 | 0.001532 | 0.001409 | 0.005718 | 0.00746 | 0.009504 |
| V_tcs_lpm | T_amb outside | 280 | 0.001738 | 0.0008295 | 0.006804 | 0.007619 | 0.007931 |
| Re_max | T_amb inside | 104840 | 0.002524 | 0.01487 | 0.04946 | 0.05901 | 0.06849 |
| Re_max | T_amb outside | 280 | -0.01926 | 0.03714 | 0.05971 | 0.06282 | 0.0649 |

## Optimizer events

- Problems: 105120, all clean after the repair above.
- With a rejected setting: 875 (929 rejections); z above 1.645: 875.
- Fallbacks (no grid point met the margins, solver accepted): 0.
- T_amb outside the dataset range: 280.
