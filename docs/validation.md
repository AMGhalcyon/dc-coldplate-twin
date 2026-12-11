# Validation results (SPEC §8)

Status per check. This is filled in as checks are implemented; the final version is due on Day 26.

| ID | Check | Status | Evidence |
|---|---|---|---|
| V1 | Shah–London limits | PASS | `test_coldplate.py`, `TestColdplate.m` |
| V2 | Spreading limits (ε → 1; half-space) | PASS | `test_spreading.py`, `TestSpreading.m` |
| V3 | CDU ε-NTU limits: C_r → 0 gives 1 − e^(−NTU); the C_r = 1 branch is continuous | PASS: rel. < 1e-5 at NTU 0.1, 1, 5.417, 20 (counterflow); cross-flow dry cooler C_r → 0 limit also rel. < 1e-5 and exact at C_r = 0 (expm1 form) | `test_cdu_hx.py`, `TestCduHx.m`, `test_drycooler.py`, `TestDrycooler.m` |
| V4 | Golden case, plate + junction + leakage | PASS (0.1 %) | `test_golden.py` (Appendix A + Appendix B oracle), `test_leakage.py`, `TestPlateThermal.m`, `TestLeakage.m` |
| V5 | Energy closure: per plate, tray mix, CDU (both sides), whole TCS loop, whole plant, \|res\| < 1e-6·Q | PASS. Golden: plates 1e-13 W, tray mix 2e-12 W, CDU 1e-10 W, loop and plant 0.0072 W (6e-8 of Q; the 1e-6 K loop tolerance). Sobol over the SPEC §9 ranges: 64 points in the default suite, 1024 under `pytest -m slow` (126 s, about 60 ms per call; at that speed the SPEC §10 estimate of 8760 × 3 × 3 × 200 ≈ 1.6 × 10⁷ calls is ≈ 263 h ≈ 11 days of physics calls, not 44 h); MATLAB 16 points. Plate rises sum to the CDU duty to round-off for a 20 K rise at 30–60 °C (enthalpy secant, D20) | `test_solve_rack.py`, `test_enthalpy.py`, `TestSolveRack.m`, `TestEnthalpy.m` |
| V6 | MATLAB ↔ Python: 1024 Sobol points plus 7 edge rows; status, mode and flags exact; numeric outputs scaled error ≤ 1e-8 (D23) | PASS: 1031 cases, worst scaled error 3.0e-12 (kappa_max), worst plain relative change 3.8e-10 (W_chiller_W), T_j_max 7.8e-13; statuses, modes and flags identical. Local run, R2026a. CI job 3 (manual dispatch), R2023b: PASS, run 48810214629 on `9be5150` (2026-12-11), same 1031 cases and statuses; worst values for kappa_max, T_j_max and W_chiller_W as in the local run. Earlier spot checks: D14, D19, D20, D22 | `scripts/v6_cross_check.py`, `dcct.crosscheck`, `v6_matlab_batch.m`, `test_crosscheck.py`; per output in `reports/v6_cross_check.csv` |
| V7 | Monotonicity: T_j_max rises with u, T_fws_set, R''_TIM and falls with V_fws_frac; T_j_max − T_tcs_sup falls with s_tcs. **SPEC's original claim that T_j_max falls with s_tcs is false in this model** (see below) | PASS (restated, D23) in both languages | `test_monotonicity.py` (`hypothesis`, 25 and 300 examples per input), `TestMonotonicity.m` (16 fixed pairs per input) |
| V8 | Affinity laws: pump power ∝ s³ for a pure-quadratic system | PASS: worst deviation 2.2e-16 relative (1 ulp, tol_m3s 1e-15) over s = 0.3…1.0 (criterion 0.5 %), quadratic plate mode + CDU HX n = 2 (D16). FWS pump (D17, pure-quadratic system by construction): W ∝ V_fws_frac³ with η = η_max, worst deviation 2.2e-16 relative over V_fws_frac = 0.4…1.2; s_fws = V_fws_frac/1.2 spans 1/3…1 (inside C7) | `test_pump.py`, `TestPump.m`, `test_fws_pump.py`, `TestFwsPump.m`; figure `reports/figures/pump_vs_system.png` |
| V9 | Solver-tolerance independence: every tolerance tightened 100× (solver, leakage, hydraulics, dry cooler); \|Δx\| ≤ 1e-6·scale_x, scale = P_total for powers, T in K for temperatures, \|x\| otherwise (owner, D20 item 15) | PASS: worst scaled change 8.9e-8 (Re_max) over 18 cases (golden, the free/partial boundary T_amb 24.97 °C, 16 Sobol points; 9 free, 8 partial, 1 chiller), same mode in every case. MATLAB: worst 2.0e-7 (s_fan) over 18 cases (golden, boundary, 16 MATLAB Sobol points; 12 free, 4 partial, 2 chiller), plain W_chiller change 2.6e-5 as in Python. Plain relative changes are reported below for information | `test_solve_rack.py::test_v9_tolerance_independence`, `TestSolveRack.m/v9ToleranceIndependence`; helpers `dcct.physics.compare` / `+dcct/{output_scale,scaled_errors,relative_changes}.m` (reused by V6, Day 6) |
| V10 | Plate curve vs published | REPORT, see below | `reports/figures/plate_R_vs_flow.png` |
| V13 | Leakage: root found in bracket and κ < 1 at the root (D14) | PASS on the Day 3 grid (κ ≤ 0.34, \|h(T_j)\| ≤ 1e-8 K); runaway decided in closed form, threshold exact | `test_leakage.py`, `TestLeakage.m`; full dataset check in Week 2 (D11) |

V11, V12 and V14 are not implemented yet.

## V7 — Monotonicity (D23)

**T_j_max is not monotone in pump speed.** Over 253 Sobol points of the SPEC §9 ranges it rises somewhere with s_tcs at 21 points (8.3 %) on an 8-speed grid, by up to 0.346 K above its minimum, all at u ≤ 0.57 and V_fws_frac ≤ 0.75; a 3-speed grid finds only 12 (up to 0.245 K, u 0.12–0.45). The minimum lies at s_tcs 0.5–0.9 (near 0.6 at the point first found: u 0.25, V_fws_frac 0.4375). Mechanism and reruns: `docs/physics.md` §6. The check is therefore on T_j_max − T_tcs_sup, which did not reverse at any of the 253 points on 8 speeds (smallest drop 0.175 K per 0.1 step; on 3 speeds, 0.84 K per 0.35 step).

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
- **V11, preliminary (SPEC: within a factor 1.5 of ~0.02 °C/W):** our inlet-referenced R_plate is 1.06× at 3 L/min and 1.34× at 1.5 L/min (pass), but 3.4× at 0.3 L/min (fail; the caloric term dominates at low flow). Mean-referenced: 0.94 / 1.09 / 2.1×. The formal V11 check comes with the rack model at design flow.
