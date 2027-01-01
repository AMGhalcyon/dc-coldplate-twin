# Validation results

Project owner: Anish Gangavaram. 'Owner' below means him.

Status of every check (V1 to V14, the optimizer check and two audits) and of the four hypotheses the project set out to test (H1 to H4). The estimates are the model's: nothing here is checked against measurements on real hardware.

| ID | Check | Status | Evidence |
|---|---|---|---|
| V1 | Shah–London limits | PASS | `test_coldplate.py`, `TestColdplate.m` |
| V2 | Spreading limits (ε → 1; half-space) | PASS | `test_spreading.py`, `TestSpreading.m` |
| V3 | CDU ε-NTU limits: C_r → 0 gives 1 − e^(−NTU); the C_r = 1 branch is continuous | PASS: rel. < 1e-5 at NTU 0.1, 1, 5.417, 20 (counterflow); cross-flow dry cooler C_r → 0 limit also rel. < 1e-5 and exact at C_r = 0 (expm1 form) | `test_cdu_hx.py`, `TestCduHx.m`, `test_drycooler.py`, `TestDrycooler.m` |
| V4 | Golden case, plate + junction + leakage | PASS (0.1 %) | `test_golden.py` (Appendix A + Appendix B oracle), `test_leakage.py`, `TestPlateThermal.m`, `TestLeakage.m` |
| V5 | Energy closure: per plate, tray mix, CDU (both sides), whole TCS loop, whole plant, \|res\| < 1e-6·Q | PASS. Golden: plates 1e-13 W, tray mix 2e-12 W, CDU 1e-10 W, loop and plant 0.0072 W (6e-8 of Q; the 1e-6 K loop tolerance). Sobol over the sampling ranges (`config/sampling_bounds.json`): 64 points in the default suite, 1024 under `pytest -m slow` (126 s. Day 8 serial timing: 49 ms per call in Python, 552 ms in MATLAB, D25; at the Python speed the planning estimate of 8760 × 3 × 3 × 200 ≈ 1.6 × 10⁷ calls is ≈ 215 h ≈ 9 days of physics calls in one process, not 44 h); MATLAB 16 points. Plate rises sum to the CDU duty to round-off for a 20 K rise at 30–60 °C (enthalpy secant, D20) | `test_solve_rack.py`, `test_enthalpy.py`, `TestSolveRack.m`, `TestEnthalpy.m` |
| V6 | MATLAB ↔ Python: 1024 Sobol points plus 7 edge rows; status, mode and flags exact; numeric outputs scaled error ≤ 1e-8 (D23) | PASS: 1031 cases, worst scaled error 3.0e-12 (kappa_max), worst plain relative change 3.8e-10 (W_chiller_W), T_j_max 7.8e-13; statuses, modes and flags identical. Local run, R2026a. CI job 3 (manual dispatch), R2023b: PASS, run 48810214629 on `9be5150` (2026-12-11), same 1031 cases and statuses; worst values for kappa_max, T_j_max and W_chiller_W as in the local run. CI job 3 on `06860aa` (2026-12-14, run 49279415458): PASS, 1031 cases. Earlier spot checks: D14, D19, D20, D22 | `scripts/v6_cross_check.py`, `dcct.crosscheck`, `v6_matlab_batch.m`, `test_crosscheck.py`; per output in `reports/v6_cross_check.csv` |
| V7 | Monotonicity: T_j_max rises with u, T_fws_set, R''_TIM and falls with V_fws_frac; T_j_max − T_tcs_sup falls with s_tcs. **The original claim that T_j_max falls with s_tcs is false in this model** (see below) | PASS (restated, D23) in both languages | `test_monotonicity.py` (`hypothesis`, 25 and 300 examples per input), `TestMonotonicity.m` (16 fixed pairs per input) |
| V8 | Affinity laws: pump power ∝ s³ for a pure-quadratic system | PASS: worst deviation 2.2e-16 relative (1 ulp, tol_m3s 1e-15) over s = 0.3…1.0 (criterion 0.5 %), quadratic plate mode + CDU HX n = 2 (D16). FWS pump (D17, pure-quadratic system by construction): W ∝ V_fws_frac³ with η = η_max, worst deviation 2.2e-16 relative over V_fws_frac = 0.4…1.2; s_fws = V_fws_frac/1.2 spans 1/3…1 (inside C7) | `test_pump.py`, `TestPump.m`, `test_fws_pump.py`, `TestFwsPump.m`; figure `reports/figures/pump_vs_system.png` |
| V9 | Solver-tolerance independence: every tolerance tightened 100× (solver, leakage, hydraulics, dry cooler); \|Δx\| ≤ 1e-6·scale_x, scale = P_total for powers, T in K for temperatures, \|x\| otherwise (owner, D20 item 15) | PASS: worst scaled change 8.9e-8 (Re_max) over 18 cases (golden, the free/partial boundary T_amb 24.97 °C, 16 Sobol points; 9 free, 8 partial, 1 chiller), same mode in every case. MATLAB: worst 2.0e-7 (s_fan) over 18 cases (golden, boundary, 16 MATLAB Sobol points; 12 free, 4 partial, 2 chiller), plain W_chiller change 2.6e-5 as in Python. Plain relative changes are reported below for information | `test_solve_rack.py::test_v9_tolerance_independence`, `TestSolveRack.m/v9ToleranceIndependence`; helpers `dcct.physics.compare` / `+dcct/{output_scale,scaled_errors,relative_changes}.m` (reused by V6, Day 6) |
| V10 | Plate curve vs published | REPORT, see below | `reports/figures/plate_R_vs_flow.png` |
| V11 | Plate resistance vs ~0.02 °C/W (within a factor 1.5) | REPORT: 0.58–1.26× across all definitions at the golden flow; only exact source-average spreading without the caloric term is below the band. Source not read, definition unknown | `reports/figures/plate_R_design_v11.png`, `scripts/plot_v11_plate_total.py`, `test_spreading_exact.py` |
| V12 | Chiller power sensitivity vs the 2–3 %/K rule of thumb | REPORT: 2.69 %/K at conventional chilled water (7 °C / 35 °C), inside the rule; 3.47 %/K at 18 °C / 35 °C, above it, mainly because the lift is smaller. See below | `reports/figures/chiller_sensitivity_v12.png`, `scripts/plot_v12_chiller_sensitivity.py`, `test_chiller.py::test_setpoint_sensitivity_is_inverse_evap_temperature_plus_inverse_lift` |
| V13 | Leakage: root found in bracket and κ < 1 at the root (D14) | PASS on the Day 3 grid (κ ≤ 0.34, \|h(T_j)\| ≤ 1e-8 K) and on the full dataset v1 (κ < 1, max 0.184, on all 32 754 solved rows of 32 768, D25); runaway decided in closed form, threshold exact | `test_leakage.py`, `TestLeakage.m`; `check_dataset` in `dcct/data/generate.py` (runs before every dataset is saved) |
| V-OPT | Optimizer against a brute-force solver grid, 20 conditions (D40) | PASS: 20 of 20 `verified` by the solver and none above the best feasible grid point (30 × 20 × 10) by more than 1 %; in all 20 it is below that point, by 0.14 to 1 363 W. A weak bound below the grid's resolution | `reports/vopt_v1.csv`, `reports/figures/vopt_gap.png`, `scripts/run_optimizer.py --vopt`, `test_optimize.py` |
| Audit | Policy C: surrogate against solver (the plan asked for 5 % of the hours; done on all 105 120; D41) | REPORT: 105 119 hours verified under the rule fixed before the run; one was 0.0019 K over C1 and was repaired after the result was seen, and only then does every hour meet C1–C7. Largest difference: P_total 5.3 W, T_j_max 0.013 K. MATLAB re-solve of 1024 hours: worst scaled error 1.8e-13 | `reports/policy_c_v2.md`, `reports/policy_c_audit_v2.csv`, `reports/policy_c_v1.md`, `scripts/run_policy_c.py`, `test_policy_c.py` |
| Best fixed | Best fixed setting per site, workload and W-class, the baseline for policy C (D41) | REPORT: 12 settings, each solved for all 8 760 hours with no limit broken, verified at the first margin (z = 1.645); MATLAB re-solve of 1024 hours: worst scaled error 8.0e-14. Added after the policy C results and tuned with full-year hindsight | `reports/best_fixed_v1.md`, `reports/best_fixed_v1.csv`, `scripts/run_best_fixed.py`, `test_best_fixed.py` |
| H1 | Warm-water operation (W32/W40) removes most chiller hours in Dublin and Ashburn (D29) | REPORT: holds in 8 of 8 cases, reading "most" as more than half of policy A's chiller hours. Training, A to B_W32 to B_W40: Dublin 4283 to 37 to 0, Ashburn 5203 to 1812 to 186 | `reports/annual_v1.md` section 7, `reports/annual_v1.csv`, `scripts/run_annual.py` |
| H2 | Interior optimum of total power in T_fws_set, from leakage (D42) | REPORT: interior optimum inside the 15–45 °C sweep in 12 of 20 default cases (mild weather; in the others it lies beyond the sweep), none with β = 0; **fans**, not the chiller as the hypothesis said, balance leakage there, with the chiller off. MATLAB re-solve of the 484 plotted rows: worst scaled error 5.9e-14 | `reports/leakage_optimum_v1.csv`, `reports/figures/leakage_optimum.png`, `scripts/run_leakage_optimum.py`, `test_leakage_optimum.py` |
| H3 | Optimized hourly control beats fixed warm water by a measurable margin in hot climates (D41) | REPORT: no threshold was set for "measurable", so no pass or fail. Policy C uses less energy than policy B of the same W-class in all 12 cases; at Phoenix by 1.2–2.7 %. Against the best fixed setting, hourly control alone gives 0.6–1.4 % there: the smaller part of the saving at W32, and most or all of it at W40 | `reports/policy_c_v2.md`, `reports/best_fixed_v1.csv` |
| H4 | Two GPUs in series save pump power but are limited by the downstream GPU's temperature (D47) | REPORT: both parts hold in 9 of 9 conditions. At the same flow through each plate the pump needs 62–64 % less power, and the second GPU is the hottest, 4.8–8.0 K above one GPU per branch. MATLAB re-solve of the 1 278 rows: worst scaled error 2.2e-12 | `reports/series_topology_v1.csv`, `scripts/run_series_topology.py`, `test_series_topology.py` |

V14 (optional: a finite-element check of the base plate) is not implemented.

## V7 — Monotonicity (D23)

**T_j_max is not monotone in pump speed.** Over 253 Sobol points of the sampling ranges it rises somewhere with s_tcs at 21 points (8.3 %) on an 8-speed grid, by up to 0.346 K above its minimum, all at u ≤ 0.57 and V_fws_frac ≤ 0.75; a 3-speed grid finds only 12 (up to 0.245 K, u 0.12–0.45). The minimum lies at s_tcs 0.5–0.9 (near 0.6 at the point first found: u 0.25, V_fws_frac 0.4375). Mechanism and reruns: `docs/physics.md` §6. The check is therefore on T_j_max − T_tcs_sup, which did not reverse at any of the 253 points on 8 speeds (smallest drop 0.175 K per 0.1 step; on 3 speeds, 0.84 K per 0.35 step).

**V_fws_frac:** no rise in T_j_max at any of 256 points on 8 flows (smallest drop 0.012 K per step).

**Pass rule:** hot-side value − cool-side value ≥ −2·`solver.tol_K` (2e-6 K).
- Each solve leaves about tol_K·c/(1 − c)·1/(1 − κ) ≈ 0.93·tol_K of error on T_j, with c = 0.457 the loop contraction (physics.md §6) and κ ≈ 0.1 the leakage slope.
- A comparison uses two independent solves, so their difference can reach about 2·tol_K.
- Near runaway κ → 1 and the bound grows, but so does the step in T_j itself.
- For T_j_max − T_tcs_sup the same bound is conservative: both come from the same pass, and the rise depends on T_tcs_sup only through the fluid properties.

**Hot and cool side:** hot is u↑, T_fws_set↑, R''_TIM↑, s_tcs↓, V_fws_frac↓. A hot point with no steady state (runaway or out of the property table) passes; a cool point alone without one fails.

V9 per output (maximum over the 18 cases; tolerances unchanged, `solver.tol_K` = 1e-6 K). The plain relative change is information only, kept so a regression is visible:

| Output | Scaled (criterion) | Plain relative | Note |
|---|---|---|---|
| T_j_max, T_tcs_sup, T_tcs_ret, T_fws_ret | 8.2e-9 | ≤ 9.6e-8 | |
| T_coil_out_C | 3.0e-8 | 2.2e-6 | coil outlet near 3.75 °C: small °C denominator (diagnostic) |
| V_tcs_lpm, dp_tcs_kPa | ≤ 5.8e-9 | ≤ 5.8e-9 | |
| V_fws_lpm, s_fws, W_pump_fws_W | 0 | 0 | closed form, no tolerance |
| s_fan | 7.2e-8 | 7.2e-8 | |
| P_IT_W, P_total_W, pPUE_cool | ≤ 1.1e-8 | ≤ 1.1e-8 | |
| W_pump_tcs_W | 3.7e-11 | 2.2e-9 | |
| W_fan_W | 1.1e-9 | 2.2e-7 | |
| W_chiller_W | 8.7e-9 | **9.1e-6 at golden (16.0699 → 16.0701 W), 2.6e-5 at T_amb 24.97 °C (5.6969 → 5.6970 W)** | Q_trim is a small difference of two ~120 kW quantities, so its relative sensitivity is unbounded as Q_trim → 0; the absolute change is 1.5e-4 W, about 1.2e-9 of P_total |
| P_cool_W | 8.7e-9 | 7.9e-8 | |
| Re_max | 8.9e-8 | 8.9e-8 | worst scaled value |
| kappa_max | 3.1e-8 | 3.1e-8 | |

Day 4 hand-checkable flow splits (topology 1: four 1-plate GPU branches against one 2-plate CPU branch, 13 L/min per tray), exact to 1e-9 relative in both languages:
- **Linear plates** (K_plate = 0): x = V/4.5, y = x/2.
- **Quadratic plates:** x = V/(4 + 1/√2), y = x/√2.
- **Topology 2:** three identical 2-plate branches, each V/3.

## V10 — Plate resistance vs flow (report)

**Figure:** `reports/figures/plate_R_vs_flow.png` (`scripts/plot_plate_R_vs_flow.py`), PG25 at 40 °C, 0.3–3 L/min per plate, golden-case geometry.

**Published reference:** MSI data for the GB300 cold plate, as reported by StorageReview: B. Beeler, "MSI XpertStation WS300 thermals: why a 1300 W GB300 does not throttle on a desk", StorageReview, 14 Sep 2026, <https://www.storagereview.com/review/msi-xpertstation-ws300-thermals-why-a-1300w-gb300-does-not-throttle-on-a-desk>. **The article is sponsored by MSI** and the data are MSI's, not independent measurements.
- Three points: **0.031 °C/W at 0.3 L/min, 0.017 at 1.5 L/min, 0.012 at 3 L/min**.
- Definition: "coolant to plate" only (e.g., 1.7 °C per 100 W at 1.5 L/min). The article does not say which coolant temperature (inlet, mean or outlet), which plate temperature (peak, average or lid), the coolant (water or PG25), the source footprint, or the plate geometry.

**Consequence:** V10 is a plausibility comparison, not a validation. Our geometry and definitions are not MSI's.

### Why R_cal carries the flow sensitivity
- **R_cal = 1/(ṁ c_p) = 1/(ρ c_p V̇)** is exactly inversely proportional to flow: halve the flow and the coolant warms twice as much for the same heat. From 0.3 to 3 L/min it falls 10× (0.0499 → 0.0050 K/W).
- **R_conv barely moves** (0.0050 → 0.0046 K/W, −8 %). In fully developed laminar flow, Nu is a constant fixed by channel shape (E3), so h = Nu·k/D_h does not depend on velocity. The small change comes only from the Hausen entry term (E4), which grows weakly with Gz ∝ Re.
- **R_base barely moves** (0.0122 → 0.0116 K/W, −4.6 %). It is conduction in copper. Flow enters only through the Biot number via h_eff, and the spreading function Φ is weak in Bi at Bi ≈ 5.
- Hence R_plate ≈ (flow-independent part) + B/V̇, with B = 1/(ρ c_p) per unit flow.

  | | R_base + R_conv (flow-independent part) | B = 1/(ρ c_p) |
  |---|---|---|
  | At 1.5 L/min | 0.0167 K/W | |
  | At 3 L/min | 0.0162 K/W | |
  | PG25, 40 °C | | 0.01497 K·(L/min)/W |

  Raising flow only attacks the R_cal term, with diminishing returns ∝ 1/V̇. This is why more pump power buys less T_j than intuition says. Past ≈ 1.3 L/min, R_cal is no longer the largest term, R_base is.

### Slope: three points do not fit one caloric reference
An earlier version of this report fitted only the 1.5 and 3 L/min points and found B = 0.01500 K·(L/min)/W, within 0.2 % of the inlet-referenced 1/(ρ c_p). **That claim is withdrawn: it was a two-point artefact.** With MSI's 0.3 L/min point included:

| Fit to MSI points | A [K/W] | B [K·(L/min)/W] |
|---|---|---|
| 1.5 and 3 L/min | 0.0070 | 0.01500 |
| 0.3 and 1.5 L/min | 0.0135 | 0.00525 |
| All three (least squares) | 0.0115 | 0.00592 (residuals up to 0.0016 K/W) |

- **Inlet-referenced is impossible at 0.3 L/min if the quoted flow carries the plate's full heat.** The coolant temperature rise alone is then R_cal = 0.0499 K/W (PG25) or 0.0482 (water), above MSI's total of 0.031. Either MSI uses a warmer coolant reference, or the point is not a full-heat measurement: 1300 W at 0.3 L/min implies a ≈ 65 K coolant rise, so it may be modelled or extrapolated.
- **Mean-referenced does not fit either.** MSI − R_cal/2 should be a near-constant flow-independent part, but it comes out as 0.006 / 0.012 / 0.0095 K/W at 0.3 / 1.5 / 3 L/min (PG25; water is within 0.001).
- **Outlet-referenced is implausible.** MSI's figure would then be the whole flow-independent part, which would have to fall 2.6× from 0.3 to 3 L/min. In a laminar plate that part changes by about 8 % (our R_base + R_conv).
- **Not excluded: a partial caloric reference.** With θ·R_cal for θ ≈ 0.3–0.4 (for example a local coolant temperature upstream of mid-length), the remainder is 0.016 / 0.014 / 0.0105 K/W at θ = 0.3, falling only mildly with flow. The all-three least-squares slope is 0.40 × 1/(ρ c_p).
- So none of the inlet, mean or outlet definitions reproduces all three MSI points. The undisclosed definitions do not let us confirm the partial-reference reading.

| Flow [L/min] | MSI [°C/W] | Ours, inlet-referenced | Ours, mean-referenced (R_cal/2) |
|---|---|---|---|
| 0.3 | 0.031 | 0.0671 | 0.0422 |
| 1.5 | 0.017 | 0.0267 | 0.0217 |
| 3.0 | 0.012 | 0.0212 | 0.0187 |

### Offset
At 1.5 L/min, our flow-independent part (R_base + R_conv) is 0.0167 K/W. A partial breakdown of how far it moves under more favourable definitions:

| Step | Flow-independent part [K/W] | Removes |
|---|---|---|
| This model (Lee centre spreading + R_conv) | 0.0167 | — |
| Exact series instead of Lee, centre value (D12) | 0.0139 | 0.0028 |
| Exact series, source-**average** instead of centre | 0.0118 | 0.0021 |

MSI's implied flow-independent part is 0.007–0.012 K/W at 1.5 L/min, depending on the reference definition (inlet and mean, respectively). The exact series with the source average lands inside that range. Plausible causes of any remaining gap, not verified: a larger heat-transfer area or finer fins; a larger source footprint (less spreading); a different plate-temperature definition; or water coolant.

**Verdict:**
- **Magnitude:** our plate is 1.6–2.2× MSI's figures under our inlet-referenced definition (PG25), and 1.3–1.6× under the mean-referenced one. Our model is conservative (D12 Lee bias, peak rather than average plate temperature), in the expected direction. The inlet reference itself is a definition difference, not a bias.
- **Slope:** not comparable. MSI's three points are not consistent with any single caloric reference, so the earlier "slope matches" conclusion is withdrawn.
- **Source quality:** vendor data in a sponsored article with undisclosed definitions. Do not use it to calibrate R_cal or any other parameter.
- **V11:** the formal check at the golden rack flow is in the V11 section below. The sweep above shows why the flow matters: inlet-referenced R_plate is 3.4× the ~0.02 °C/W reference at 0.3 L/min, which is outside any design flow.

## V11 — Plate resistance at design flow (report)

**Figure:** `reports/figures/plate_R_design_v11.png` (`scripts/plot_v11_plate_total.py`), PG25 at the golden loop mean (40.03 °C).

**Reference: ~0.02 °C/W.** Uptime Intelligence Update 433 (Bizo, 12 Nov 2025), subscription only; not read. The ~0.02 °C/W value is second-hand and unverified; its definition (which resistances, flow, coolant reference) is unknown.

**Definitions.** Because the reference's definition is unknown, every definition is shown, at the golden GPU-plate flow only: 2.18 L/min (s_tcs 0.76). Band: a factor 1.5 either side of 0.02, i.e. 0.0133–0.0300 K/W.
- **Base plate → coolant:** R_base + R_conv (E7, E6), without R_TIM and R_jc, with the caloric term excluded or at the mean fluid (R_cal/2). R_base is Lee (E7, centre; the model), the exact series at the source centre, or the exact series averaged over the source (D12 oracle).
- **The model's own:** Lee, lid → coolant (E9 without R_jc), inlet- or mean-referenced, without or with TIM.

| Definition | R [K/W] | Ratio to 0.02 |
|---|---|---|
| Lee (centre), no caloric term | 0.0165 | 0.82× |
| exact, centre, no caloric term | 0.0137 | 0.69× |
| exact, source average, no caloric term | **0.0117** | **0.58×** |
| Lee (centre), + R_cal/2 | 0.0199 | 1.00× |
| exact, centre, + R_cal/2 | 0.0172 | 0.86× |
| exact, source average, + R_cal/2 | 0.0151 | 0.76× |
| model: inlet (R_plate) | 0.0234 | 1.17× |
| model: inlet, + TIM | 0.0252 | 1.26× |
| model: mean (same as Lee + R_cal/2) | 0.0199 | 1.00× |
| model: mean, + TIM | 0.0218 | 1.09× |

The bold row is below the band.

**Verdict.** At the golden flow (2.18 L/min), the plate is 0.58–1.26× of 0.02 K/W across all definitions tried (the model's own, inlet-referenced with Lee spreading: 1.17×), and within the factor-1.5 band in all but one. If the reference means base plate → coolant, conduction + convection, no TIM (caloric term excluded or mean-referenced), it is 0.58–1.00×: at or below 0.02 K/W, and below the band only with exact source-average spreading and no caloric term (0.58×). The reference's definition and contact area are unknown, so this is a magnitude check only.

**Accuracy of Lee's closed forms** (Yovanovich, Culham & Teertstra (1998), *IEEE Trans. CPMT-A* 21(1), 168–176, doi:10.1109/95.679046, eqs. 27–30 and p. 173). Lee et al. report their closed forms to be within ±10 % of exact results, without saying where the largest errors occur (Yovanovich et al. 1998, p. 173). At the golden plate (ε 0.667, τ 0.059, Bi 5.1) the centre formula (E7) is +36.5 % on the spreading term (+30.7 % on R_base) against the exact series, while Lee's area-average formula (eq. 27) is −4.2 % (−3.3 % on R_base). E7 stays as it is (D12).

**Discussion.**
- **The result depends on the definition.** At the golden flow, the spreading measure moves R_base + R_conv by 0.0048 K/W (Lee 0.0165, source average 0.0117), the caloric term adds 0.0034 K/W (mean) or 0.0069 K/W (inlet), and TIM adds about 0.002 K/W.
- **Which definition is the right comparison is open,** because the reference's is unknown.
- **Without the caloric term, the resistance is nearly flow-independent,** because the laminar h barely changes with flow (`plate_R_vs_flow.png`, V10). Flow matters mainly through R_cal.
- **The Lee bias (D12) is visible here:** Lee is 0.0028 K/W above the exact centre value. The model stays conservative for T_j.

## V12 — Chiller sensitivity to the FWS setpoint (report)

**Figure:** `reports/figures/chiller_sensitivity_v12.png` (`scripts/plot_v12_chiller_sensitivity.py`).

**Reference: 2–3 %/K (an industry rule of thumb).** Data Center Dynamics (D. Swinhoe, "Hot water, cold water", 31 Jul 2024, <https://www.datacenterdynamics.com/en/analysis/hot-water-cold-water/>, read in full by the owner) quotes Johnson Controls: "for every 1°C (1.8°F) increase in the temperature of chilled water, there is approximately 2-3 percent savings in power consumption for a typical chiller". Chiller type and lift are not stated. The same passage puts legacy chilled-water setpoints at 6–7 °C and optimized ones at 10 °C or higher, which suggests the rule refers to conventional setpoints (an inference from placement; the article does not say so).

**Other published figures,** converted from °F (× 1.8):

| Source | As published | Per kelvin |
|---|---|---|
| LBNL-58635 (Xu, 2005), centrifugal chillers | efficiency +1–2 % per degree | 1.8–3.6 %/K |
| DOE fact sheet (2011), text (its footnote 3: BetterBricks) | "in some cases", about 2 % energy per 1 °F of reset | about 3.6 %/K |
| DOE table (citing LBNL 2003), chilled-water reset, fixed-speed drives | 0.5–0.75 % (kW/ton) per °F | 0.9–1.35 %/K |
| DOE table (citing LBNL 2003), chilled-water reset, variable-speed drives | 2.0–3.0 % (kW/ton) per °F | 3.6–5.4 %/K |

- **LBNL's unit is inferred.** The sentence says "one degree" with no unit; °F follows from its example that 55 °F water is 15–30 % more efficient than 40 °F water. It states an efficiency gain, which equals a power cut to first order.
- **DOE table source:** DOE Hospital Energy Alliance, Chillers Fact Sheet (Aug 2011), citing LBNL, 'Chiller Controls-related Energy Saving Opportunities' (Jan 2003); the LBNL 2003 report itself was not read.

**Definition.** The fall in chiller power per +1 K of T_fws_set at fixed trim duty and fixed T_amb, by a central difference of `chiller()` (±0.5 K). Because W ∝ T_cond/T_evap − 1, the closed form is −d ln W/dT_set = 1/T_evap + 1/lift (η_II cancels), tested at three points (`test_chiller.py`, rel. 1e-4). Points where the 3 K lift clip touches the difference are omitted from the figure.

**Result.**

| Case (T_fws_set / T_amb) | ΔT_c | Lift | Sensitivity |
|---|---|---|---|
| Conventional chilled water, 7 °C / 35 °C | 10 K | 43 K | **2.69 %/K** |
| Appendix A, 18 °C / 35 °C | 10 K | 32 K | **3.47 %/K** |
| 18 °C / 35 °C | 15 K | 37 K | 3.05 %/K |
| 18 °C / 35 °C | 20 K | 42 K | 2.73 %/K |
| Golden setpoint, 32 °C / 45 °C | 10 K | 28 K | 3.90 %/K |

In this model 2–3 %/K corresponds to a lift of about 38–61 K.

**Discussion.**
- **Lift explains most of the difference.** At conventional chilled-water conditions the model is inside the rule (2.69 %/K). At 18 °C / 35 °C it is above it, mainly because a warmer setpoint leaves a smaller lift, and the sensitivity is 1/T_evap (about 0.35 %/K) plus 1/lift.
- **The size of the excess depends on ΔT_c, which is ASSUMED (10 K).** With 15 K the 18 °C / 35 °C value is 3.05 %/K, and with 20 K it is 2.73 %/K, inside the rule.
- **Against the other figures:** 3.47 %/K is above the Johnson Controls 2–3 %/K but inside LBNL's 1.8–3.6 %/K. It lies between DOE's fixed-speed and variable-speed ranges, just below the variable-speed one.
- **Constant η_II is a secondary contributor, not verified.** If a real compressor's efficiency falls at small lift, its power drops less per kelvin there than in this model.
- **Fixed duty only.** In `solve_rack` the trim duty also depends on T_fws_set, so the plant-level P_cool sensitivity differs; it was not computed here.
- **Consequence for later weeks.** Only if the rule describes the same quantity at the same lift does the model overstate the saving from raising T_fws_set at 18 °C / 35 °C, by 16–74 % (3.47 against 3 and 2 %/K). The surrogate and optimizer inherit the model's sensitivity either way.

## Reference values

Comparison targets for the report checks. They are not model inputs (D24).

| Value | Source | Status | Used in |
|---|---|---|---|
| 0.031 / 0.017 / 0.012 °C/W at 0.3 / 1.5 / 3 L/min | MSI via StorageReview (14 Sep 2026), sponsored | read; definitions undisclosed | V10 |
| ~0.02 °C/W | Uptime Intelligence Update 433 (12 Nov 2025), second-hand | subscription only, **not read**; definition unknown | V11 |
| 2–3 %/K | Johnson Controls via Data Center Dynamics (31 Jul 2024) | read in full by the owner | V12 |
| 1–2 % per °F (1.8–3.6 %/K) | LBNL-58635 (Xu, 2005) | read in full by the owner; °F inferred | V12 context |
| ~2 % per °F (text) | DOE Chillers Fact Sheet (Aug 2011) | read | V12 context |
| 0.5–0.75 % (fixed-speed), 2.0–3.0 % (variable-speed) per °F | same fact sheet, table citing LBNL (Jan 2003) | fact sheet read; LBNL 2003 not read | V12 context |
