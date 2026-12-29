# Best fixed setting and the split of policy C's saving (v1)

**Added after the policy C results were seen (D41).** Each setting is tuned with full-year hindsight: one T_fws_set, s_tcs and V_fws_frac for the whole year, the lowest annual P_total with no hour over C1–C7. Model-estimated; not a real-world saving. Totals are solve_rack's.

## The settings

| site | workload | w_class | status | T_fws_set | s_tcs | V_fws_frac | z | shortlist_rank | slsqp_used | steps |
|---|---|---|---|---|---|---|---|---|---|---|
| phoenix | training | W32 | verified | 32 | 0.6261 | 0.6667 | 1.645 | 1 | True | 1 |
| phoenix | training | W40 | verified | 36.15 | 0.7424 | 0.8859 | 1.645 | 1 | True | 1 |
| phoenix | inference | W32 | verified | 32 | 0.5514 | 0.5821 | 1.645 | 1 | True | 1 |
| phoenix | inference | W40 | verified | 37.03 | 0.6675 | 0.8035 | 1.645 | 1 | True | 1 |
| ashburn | training | W32 | verified | 30.58 | 0.6234 | 0.7476 | 1.645 | 1 | True | 1 |
| ashburn | training | W40 | verified | 30.58 | 0.6234 | 0.7476 | 1.645 | 1 | True | 1 |
| ashburn | inference | W32 | verified | 29.98 | 0.5638 | 0.6759 | 1.645 | 2 | True | 1 |
| ashburn | inference | W40 | verified | 29.98 | 0.5637 | 0.6757 | 1.645 | 1 | True | 1 |
| dublin | training | W32 | verified | 23.96 | 0.6137 | 0.7236 | 1.645 | 1 | True | 1 |
| dublin | training | W40 | verified | 23.96 | 0.6137 | 0.7236 | 1.645 | 1 | True | 1 |
| dublin | inference | W32 | verified | 22.92 | 0.5552 | 0.6533 | 1.645 | 2 | True | 1 |
| dublin | inference | W40 | verified | 22.92 | 0.5551 | 0.6532 | 1.645 | 1 | True | 1 |

## C's saving over B: better fixed setting + hourly control

B − C = (B − F) + (F − C), F the best fixed setting; percentages of B's total. Where B has hours over a limit, B is not a like-for-like comparison.

| site | workload | w_class | E_B_MWh | E_F_MWh | E_C_MWh | saving_MWh | saving_pct | from_fixed_MWh | from_fixed_pct | from_hourly_MWh | from_hourly_pct | B_hours_over_a_limit |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ashburn | inference | W32 | 773.1 | 768.5 | 759 | 14.09 | 1.823 | 4.609 | 0.5962 | 9.484 | 1.227 | 0 |
| ashburn | inference | W40 | 776 | 768.5 | 757.6 | 18.4 | 2.371 | 7.524 | 0.9696 | 10.88 | 1.402 | 0 |
| ashburn | training | W32 | 979 | 975.7 | 966 | 13.01 | 1.329 | 3.331 | 0.3402 | 9.681 | 0.9888 | 0 |
| ashburn | training | W40 | 981.8 | 975.7 | 964.5 | 17.29 | 1.761 | 6.09 | 0.6203 | 11.2 | 1.141 | 370 |
| dublin | inference | W32 | 764.1 | 756.8 | 752.4 | 11.67 | 1.527 | 7.234 | 0.9468 | 4.437 | 0.5807 | 0 |
| dublin | inference | W40 | 774.1 | 756.8 | 752.4 | 21.73 | 2.807 | 17.29 | 2.234 | 4.442 | 0.5738 | 0 |
| dublin | training | W32 | 968.5 | 963 | 959.1 | 9.421 | 0.9728 | 5.432 | 0.5608 | 3.99 | 0.412 | 0 |
| dublin | training | W40 | 979.5 | 963 | 959 | 20.49 | 2.092 | 16.49 | 1.684 | 3.995 | 0.4078 | 370 |
| phoenix | inference | W32 | 807.6 | 791.9 | 785.7 | 21.88 | 2.71 | 15.68 | 1.942 | 6.204 | 0.7683 | 0 |
| phoenix | inference | W40 | 790.6 | 787.4 | 776 | 14.62 | 1.849 | 3.219 | 0.4071 | 11.4 | 1.442 | 0 |
| phoenix | training | W32 | 1017 | 1002 | 995.8 | 21.14 | 2.079 | 14.55 | 1.431 | 6.584 | 0.6475 | 0 |
| phoenix | training | W40 | 998.3 | 998.5 | 986.1 | 12.2 | 1.222 | -0.1138 | -0.0114 | 12.31 | 1.233 | 370 |

## Hours near the junction limit and at the lowest set point (policy C)

| site | workload | w_class | pct_above_89.9 | pct_at_lower_bound |
|---|---|---|---|---|
| ashburn | inference | W32 | 3.025 | 29.24 |
| ashburn | inference | W40 | 4.966 | 29.13 |
| ashburn | training | W32 | 4.167 | 24.38 |
| ashburn | training | W40 | 6.336 | 24.33 |
| dublin | inference | W32 | 0.04566 | 21.83 |
| dublin | inference | W40 | 0.02283 | 21.51 |
| dublin | training | W32 | 0.05708 | 10.22 |
| dublin | training | W40 | 0.05708 | 10.23 |
| phoenix | inference | W32 | 14.39 | 4.76 |
| phoenix | inference | W40 | 18.64 | 4.646 |
| phoenix | training | W32 | 26.99 | 1.495 |
| phoenix | training | W40 | 35.07 | 1.484 |

C's IT energy is higher than B W32's only in: phoenix inference W32, phoenix inference W40, phoenix training W32, phoenix training W40.

## Limitations

- Many of C's cold hours sit at the lower bound of T_fws_set: up to 29 % of a case's hours (ashburn). The bound is the dataset's, so what lies below it is not known.
- C's settings, and the fixed ones here, were chosen and checked at the default leakage; at other leakage they are not verified.
