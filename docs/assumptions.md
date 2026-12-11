# Assumption register

Seeded from SPEC §7. Status: **VERIFIED** (source), **LITERATURE** (range), **ASSUMED**.
Config keys refer to `config/reference_rack.json`. Sobol columns are filled in Week 2.

| Parameter | Config key | Value | Unit | Status | Source / note | Plausible range | Sobol S_T (T_j_max) | Sobol S_T (P_total) |
|---|---|---|---|---|---|---|---|---|
| GPU TDP | `gpu_tdp_W` | 1400 | W | LITERATURE | Blackwell-Ultra-class parts reported ~1.4 kW | — | — | — |
| CPU power | `cpu_power_W` | 300 | W | ASSUMED | | — | — | — |
| Trays | `n_trays` | 18 | – | ASSUMED | illustrative NVL72-class | — | — | — |
| GPUs per tray | `gpus_per_tray` | 4 | – | ASSUMED | illustrative NVL72-class | — | — | — |
| CPUs per tray | `cpus_per_tray` | 2 | – | ASSUMED | SPEC §4 (2 CPUs per tray) | — | — | — |
| Q_other_liquid | `q_other_liquid_W` | 8400 | W | ASSUMED | to reach ~120 kW | — | — | — |
| Design flow ratio (normal) | `design_flow_lpm_per_kW` | 1.5 | L/min/kW | LITERATURE | OCP OAI System Liquid Cooling Guidelines (2023) §1.3: 1.25–2.0 L/min/kW for a 7.5–12 K coolant rise, PG25 basis; typical 1.5 | 1.25–2.0 | — | — |
| Design flow ratio (s = 1) | `design_flow_lpm_per_kW_full_speed` | 2.0 | L/min/kW | LITERATURE | OCP OAI System Liquid Cooling Guidelines (2023) §1.3, upper end | 1.25–2.0 | — | — |
| FWS design flow | `v_fws_design_lpm` | 150 | L/min | ASSUMED | SPEC §9 / Appendix A | — | — | — |
| Tray topology | `gpus_in_series` | 1 | – | ASSUMED | baseline = 4 GPU plates in parallel; 2 is a decision/sampled variable (SPEC §4, §9) | {1, 2} | — | — |
| TCS design flow | `design.v_tcs_lpm` | 180 | L/min | LITERATURE | 1.5 L/min/kW × 120 kW; Appendix A CDU sizing | — | — | — |
| FWS supply temp (design) | `design.T_fws_sup_C` | 32 | °C | ASSUMED | Appendix A CDU sizing | 15–45 (§9) | — | — |
| Dry-cooler air inlet (design) | `design.T_air_in_C` | 25 | °C | ASSUMED | Appendix A dry-cooler sizing | — | — | — |
| Dry-cooler air ΔT (design) | `design.dT_air_K` | 10 | K | ASSUMED | Appendix A dry-cooler sizing | — | — | — |
| Plate W × L | `plate.W_m`, `plate.L_m` | 0.060 × 0.060 | m | ASSUMED | | — | — | — |
| Channel width w_c | `plate.w_c_m` | 0.30e-3 | m | ASSUMED | skived-fin typical | — | — | — |
| Fin width w_f | `plate.w_f_m` | 0.20e-3 | m | ASSUMED | skived-fin typical | — | — | — |
| Channel height H_c | `plate.H_c_m` | 3.0e-3 | m | ASSUMED | skived-fin typical | — | — | — |
| Base thickness t_b | `plate.t_b_m` | 2.0e-3 | m | ASSUMED | skived-fin typical | — | — | — |
| A_src (lid footprint) | `plate.A_src_W_m`, `plate.A_src_L_m` | 0.040 × 0.040 | m | ASSUMED | | — | — | — |
| k_s (copper) | `plate.k_s_WmK` | 390 | W/m·K | VERIFIED | copper | — | — | — |
| R_jc | `plate.R_jc_KW` | 0.010 | K/W | ASSUMED | | — | — | — |
| R''_TIM | `plate.R_tim_Kcm2W` | 0.03 | K·cm²/W | LITERATURE | range 0.01–0.10 (liquid metal → paste) | 0.01–0.10 | — | — |
| Nu correlation | `plate.nu_model` | hausen | – | ASSUMED | SPEC §5.2 E4; Hausen (1943) is a circular-tube, constant-wall-temperature form used as an approximation (physics.md E4) | {hausen, fully_developed} | — | — |
| Plate port/plenum loss coefficient | `plate.K_plate` | 3.0 | – | ASSUMED | SPEC §5.2 E10 default; lumps inlet/outlet plenums and ports | — | — | — |
| Plate port inner diameter | `plate.d_port_m` | 0.006 | m | ASSUMED | SPEC §5.2 E10 default. Most sensitive plate-hydraulics assumption: Δp_ports ∝ K_plate·d_port⁻⁴ (golden case: 5 mm → 4.4 kPa, 6 mm → 2.1 kPa, 8 mm → 0.67 kPa; channels 3.6 kPa). Ports are 8–55 % of plate Δp over 0.3–3 L/min and 25–55 °C; ≈4 % of loop Δp at design. Candidate for the Week 2 Sobol list (owner decision) | 5–8 mm | — | — |
| Laminar regime upper bound | `plate.Re_laminar_max` | 2000 | – | LITERATURE | SPEC §5.2 regime guard; 2000–3000 flagged "transitional" | — | — | — |
| Turbulent regime lower bound | `plate.Re_turbulent_min` | 3000 | – | LITERATURE | SPEC §5.2 regime guard; above it `coldplate` raises (decisions.md D8) | — | — | — |
| f_leak | `leakage.f_leak` | 0.15 | – | ASSUMED | sensitivity-tested | — | — | — |
| β | `leakage.beta_perK` | 0.012 | 1/K | ASSUMED | sensitivity-tested; Zapater et al. (2013) server fit has k₃ = 0.0475 /°C (with an additive constant), so 0.012 is not from that source | — | — | — |
| T_ref | `leakage.T_ref_C` | 85 | °C | ASSUMED | sensitivity-tested | — | — | — |
| Leakage solver tolerance | `leakage.tol_K` | 1e-9 | K | ASSUMED | Owner (D14). Absolute root tolerance of Brent (brentq `xtol`; fzero TolX scaled to it). Was 1e-6 (SPEC §5.3); tightened 100× in the V9 study | — | — | — |
| Leakage solver iteration cap | `leakage.max_iter` | 100 | – | ASSUMED | Owner (D14). Safety cap only; Brent converges on a valid bracket, so exceeding it means misconfiguration and `leakage` raises. Worst case seen 64 brentq iterations (1e-13 K from runaway; 27 at 1e-6 K). Was 50 (SPEC §5.3) | — | — | — |
| TCS fluid (viscosity reference) | `hydraulics.tcs_fluid` | pg25 | – | ASSUMED | SPEC §4 (TCS = PG25); used for μ_ref and ρ_ref in the component power law (decisions.md D19) | — | — | — |
| Viscosity reference temperature | `hydraulics.T_mu_ref_C` | 40 | °C | ASSUMED | temperature (and fluid, `hydraulics.tcs_fluid`) at which the component Δp_ref values hold; sets μ_ref and ρ_ref (decisions.md D19); matches Appendix A properties | — | — | — |
| Tray piping + QDs Δp | `hydraulics.tray_piping` | 25 kPa @ 10 L/min per tray, n = 2 | Pa, L/min | ASSUMED | SPEC §5.4 table | — | — | — |
| Rack manifolds Δp | `hydraulics.manifolds` | 15 kPa @ 240 L/min, n = 2 | Pa, L/min | ASSUMED | SPEC §5.4 table | — | — | — |
| CDU HX (TCS side) Δp | `hydraulics.cdu_hx_tcs` | 40 kPa @ 180 L/min, n = 1.8 | Pa, L/min | ASSUMED | SPEC §5.4 table; largest single loop Δp at the 240 L/min sizing point (67 kPa of 154) | — | — | — |
| Filter/strainer Δp | `hydraulics.filter` | 10 kPa @ 180 L/min, n = 2 | Pa, L/min | ASSUMED | SPEC §5.4 table | — | — | — |
| Component viscosity exponent m | `hydraulics.*.m` | CDU HX 0.2; tray piping, manifolds, filter 0 | – | ASSUMED | SPEC §5.4 gives the (μ/μ_ref)^m form but no values. Fixed geometry requires n + m = 2 (Δp = ρv²·F(Re)); a test enforces it. The HX's n = 1.8 therefore needs m = 0.2 (owner, 2026-12-08, D18; was 0). The other components are at the form-loss limit, n = 2, m = 0. The owner declined the tray-piping friction pairing n ≈ 1.85, m ≈ 0.15 (D18). Plates carry their own μ and ρ dependence via E10. The same analysis gives the density factor (ρ/ρ_ref)^(1−m), modelled with ρ_ref at `T_mu_ref_C` (owner, 2026-12-08, D19) | m = 2 − n (HX n 1.75–2) | — | — |
| Plate Δp model | `hydraulics.plate_dp_model` | physical | – | ASSUMED | E10; "quadratic" for V8 only (decisions.md D16) | {physical, quadratic} | — | — |
| Plate Δp reference flow (quadratic mode) | `hydraulics.plate_dp_V_ref_lpm` | 2.0 | L/min | ASSUMED | Appendix A plate flow; used only in quadratic mode | — | — | — |
| Hydraulic solver tolerance | `hydraulics.tol_m3s` | 1e-15 | m³/s | ASSUMED | absolute Brent tolerance for the tray split and the operating point; guaranteed ≤ 6.9e-10 relative on the smallest branch flow over s ∈ [0.3, 1], T 0–80 °C (CPU, 5.77e-6 m³/s), tightened from 1e-14 after review B (decisions.md D15) | — | — | — |
| Hydraulic solver iteration cap | `hydraulics.max_iter` | 100 | – | ASSUMED | safety cap; seen ≤ 8 iterations | — | — | — |
| Pump peak efficiency | `pump.eta_max` | 0.65 | – | ASSUMED | SPEC §5.4 | — | — | — |
| Pump efficiency floor | `pump.eta_min` | 0.2 | – | ASSUMED | SPEC §5.4 clip | — | — | — |
| Motor + VFD efficiency | `pump.eta_motor_vfd` | 0.80 | – | LITERATURE | Sourced (rated load): η_motor × η_VFD = 0.841 × 0.95 = 0.799. Motor: IE3 4-pole 50 Hz minimum at 1.1 kW, sinusoidal supply, IEC 60034-30-1:2014, read in Table 1 of ABB note 9AKK107319 (the standard itself not read). The 1.1 kW rating is a modelling choice: sizing-point shaft power is 0.95 kW (TCS) and 1.0 kW (FWS) (D18). Drive: typical PWM VFD at 100 % load, DOE Motor Systems Tip Sheet #11 (2012) Table 1, 5 hp row (the smallest listed); efficiency falls with drive size in that table, so 0.95 is an upper estimate for a drive matched to 1.1 kW. Owner, 2026-12-08 (D18); replaces SPEC §5.4's 0.90. Held constant, so part-load losses are not modelled. Only the drive has part-load data: the drive alone drops to 0.92 at 50 % load (0.77 combined, s ≈ 0.8) and 0.80 at 12.5 % (0.67 combined, s ≈ 0.5); motor part-load is not in the sources, so the real value is lower still | ≤ 0.67–0.80 (s 0.5–1; drive-only part load, upper bound) | — | — |
| Pump shut-off ratio | `pump.shutoff_ratio` | 1.3 | – of sizing-point Δp | ASSUMED | SPEC §5.4 sizing rule | — | — | — |
| Pump sizing temperature | `pump.T_size_C` | 40 | °C | ASSUMED | properties for `size_pump`; matches Appendix A (decisions.md D15) | — | — | — |
| Pump best-efficiency flow | (= sizing flow `V_design_m3s`, no key) | 240 | L/min | ASSUMED | SPEC §5.4 names V_BEP without a value; set to the s = 1 sizing flow, 2.0 L/min/kW (decisions.md D15). Owner-approved 2026-12-08 and re-confirmed on the corrected band (D18 item 5). Over s = 0.3–1 (C7) and T_tcs_sup = 17–80 °C (SPEC §9 T_fws_set ≥ 15 °C plus the 2–5 K CDU approach range), with m_HX = 0.2 and the density factor (D19), V̇/s is 0.86–1.04 × V_BEP for topology 1 (η ≥ 0.637) and 0.71–0.99 × V_BEP for topology 2 on the same pump (η ≥ 0.594 at 17 °C, s = 0.3), inside the 70–120 % POR commonly cited for ANSI/HI 9.6.3 (secondary web sources, standard not consulted; topology 2 at the edge, 0.706, at 17 °C, s = 0.3). Re-centring to maximise mean η (227 L/min) changes summed W by −0.08 % | 1.0–1.25 × V_sp (ASSUMED): the sizing point sits at 80–100 % of the best-efficiency flow. Selection practice puts rated flow at or below it (Pumps & Systems, "target selections at around 85% of BEP", pumpsandsystems.com/defining-optimal-centrifugal-pump-selection-operation; title not shown on the fetched page), i.e. V_BEP ≈ V_sp/0.85 = 1.18 × V_sp. Caveat: at 1.25 × V_sp topology 2's cold, slow corner (17 °C, s = 0.3) drops to 0.706/1.25 = 0.56 × V_BEP, η = 0.53, outside the 70–120 % preferred region; acceptable for a sensitivity range. Not on the SPEC §9 Sobol list, so the range only matters if it is added there | — | — |
| Pump efficiency vs speed (known limitation) | (model form, no key) | η = f(V̇/s) only | – | ASSUMED | Affinity laws, so there is no low-speed efficiency loss. The owner declined a correction on 2026-12-08 (D18). Review C's Sârbu–Borza estimate (Eq. (8) with η₁ = eta_max = 0.65, checked against the original) is that the real pump draws +1.5 % W for the TCS pump at 180 L/min (s = 0.76, 40 °C) and +7.4 % at s = 0.3, so modelled low-speed W is optimistic | — | — | — |
| FWS system Δp at design flow | `fws_pump.dp_sys_design_Pa` | 150 000 at `v_fws_design_lpm` (150 L/min), n = 2 | Pa | ASSUMED | SPEC §5.4: "FWS system curve = single quadratic, 150 kPa @ design flow" (decisions.md D17) | — | — | — |
| FWS pump sizing flow | `fws_pump.V_sizing_lpm` | 180 | L/min | ASSUMED | owner, 2026-12-08 (decisions.md D17): 1.2 × 150 L/min, so SPEC §9's V_fws_frac = 1.2 is reached at s_fws = 1; sizing Δp 216 kPa on the system curve | — | — | — |
| FWS pump best-efficiency flow | (= FWS sizing flow, no key) | 180 | L/min | ASSUMED | owner, 2026-12-08 (decisions.md D17). replaces the 150 L/min of an uncommitted draft (D17) | — | — | — |
| FWS pump efficiency and shut-off ratio | (shared `pump.eta_max`, `pump.eta_min`, `pump.shutoff_ratio`) | 0.65, 0.2, 1.3 | – | ASSUMED | SPEC §5.4 "same structure for the FWS pump"; same values as the TCS pump (decisions.md D17). Motor + VFD efficiency has its own row below | — | — | — |
| FWS motor + VFD efficiency | (shared `pump.eta_motor_vfd`) | 0.80 | – | LITERATURE | Same motor size as TCS: FWS shaft power at the 180 L/min sizing point is 0.003 m³/s × 216 kPa/0.65 = 1.0 kW, so it also takes a 1.1 kW motor and the same IEC 60034-30-1 / DOE Tip Sheet #11 sources apply (see the TCS row; decisions.md D18) | as TCS row | — | — |
| FWS pump speed bounds (C7) | (SPEC §5.8, no key) | s_fws ∈ [0.3, 1] | – | ASSUMED | owner, 2026-12-08 (decisions.md D17); same range as s_tcs. Over SPEC §9's V_fws_frac 0.4–1.2, s_fws = V_fws_frac/1.2 spans 1/3–1. Flag implemented on Day 5 | — | — | — |
| CPU cold plate | (= `plate`, no key) | GPU plate geometry | – | ASSUMED | owner, 2026-12-08 (decisions.md D15) | — | — | — |
| CPU branch layout | (`cpus_per_tray` in series) | 2 plates in series, 1 branch per tray | – | ASSUMED | owner, 2026-12-08 (decisions.md D15); SPEC §4 says only "CPU plates form their own parallel branch" | — | — | — |
| T_j_lim | `T_j_lim_C` | 90 | °C | ASSUMED | design limit | — | — | — |
| CDU approach @design | `cdu_approach_K` | 3.0 | K | ASSUMED | typical 2–5 K | 2–5 | — | — |
| Chiller η_II | `chiller.eta_II` | 0.5 | – | ASSUMED | | — | — | — |
| Chiller ΔT_e | `chiller.dT_evap_K` | 5 | K | ASSUMED | | — | — | — |
| Chiller ΔT_c | `chiller.dT_cond_K` | 10 | K | ASSUMED | | — | — | — |
| Dry cooler fan power | `dry_cooler_fan_power_frac` | 0.025 | – of rated heat | ASSUMED | 2.5 % | — | — | — |
| Electricity price | `electricity_price_usd_per_kWh` | 0.08 | $/kWh | ASSUMED | user-editable | — | — | — |
| Room temperature | `room.T_room_C` | 24 | °C | ASSUMED | | — | — | — |
| Room RH | `room.RH_room_min`, `room.RH_room_max` | 0.20–0.70 | – | ASSUMED | | — | — | — |
| FWS fluid | `fws_fluid` | water | – | ASSUMED | SPEC §4/§5.1 (FWS = water); enthalpy and density of the FWS stream (decisions.md D20) | — | — | — |
| CDU UA flow exponent | `cdu.UA_flow_exponent` | 0.7 | – | ASSUMED | SPEC §5.5 (plate HX, both sides turbulent, equal resistance split at design) | 0.6–0.8 | — | — |
| CDU Prandtl exponent | `cdu.Pr_exponent` | 1/3 (0.3333333333333333) | – | ASSUMED | Nu ∝ Re^0.7·Pr^(1/3), h = Nu·k/D (owner, decisions.md D21): each side's film resistance ∝ μ^(0.7−1/3)·c_p^(−1/3)·k^(−2/3), relative to the properties at the design-point stream means (TCS 39.99 °C, FWS 37.77 °C, derived in `size_cdu`, no key) | 0.3–0.4 | — | — |
| CDU fouling factor (default) | `cdu.phi_UA` | 1.0 | – | ASSUMED | SPEC §5.5 (1 = clean); overridden per run by the `phi_UA` input (SPEC §9 range 0.7–1) | 0.7–1 | — | — |
| CDU sizing property temperatures | `cdu.T_props_tcs_C`, `cdu.T_props_fws_C` | 40, 30 | °C | ASSUMED | point properties for `size_cdu` and `size_drycooler`, as Appendix A (PG25 at 40 °C, water at 30 °C; reproduce its C_r 0.8653 and 0.867) (decisions.md D20) | — | — | — |
| Balanced-HX threshold | `cdu.Cr_equal_tol` | 1e-9 | – | ASSUMED | SPEC §5.5: \|1 − C_r\| below it uses ε = NTU/(1 + NTU) (V3 continuity) | — | — | — |
| Dry-cooler UA fan exponent | `drycooler.UA_fan_exponent` | 0.6 | – | ASSUMED | SPEC §5.6 (air-side dominated) | — | — | — |
| Dry-cooler fan power exponent | `drycooler.fan_power_exponent` | 3 | – | ASSUMED | SPEC §5.6 fan affinity law | — | — | — |
| Dry-cooler sizing NTU bracket | `drycooler.NTU_max` | 50 | – | ASSUMED | upper end of the bracketed inverse ε(NTU) in `size_drycooler`; design NTU is 1.78 | — | — | — |
| Dry-cooler root tolerances | `drycooler.tol_dimless`, `drycooler.tol_K` | 1e-12, 1e-10 | –, K | ASSUMED | absolute Brent tolerances for NTU, s_fan, bypass share (dimensionless) and the partial-mode outlet (K) | — | — | — |
| Dry-cooler iteration cap | `drycooler.max_iter` | 100 | – | ASSUMED | safety cap; raises when exceeded | — | — | — |
| Loop under-relaxation | `solver.omega` | 0.7 | – | ASSUMED | SPEC §6; applied to T_tcs_sup; golden converges in 16 iterations, Sobol worst 56 | — | — | — |
| Loop tolerance | `solver.tol_K` | 1e-6 | K | ASSUMED | SPEC §6: max change of every lagged temperature. Loop/plant energy residual at golden 0.0072 W (6e-8 of Q). V9 passes with it unchanged under the scaled criterion (decisions.md D20 item 15) | — | — | — |
| Loop iteration cap | `solver.max_iter` | 200 | – | ASSUMED | SPEC §6; `ConvergenceError` with the residual history | — | — | — |
| Chiller minimum lift | `chiller.min_lift_K` | 3 | K | ASSUMED | SPEC §5.6 guard; clipped and flagged only when the chiller runs | — | — | — |
| C1 junction margin | `constraints.T_j_margin_K` | 0 | K | ASSUMED | 0 by design (owner, decisions.md D20 item 12): labels use physics truth; the risk margin z·σ̂ lives only in the optimizer (SPEC §11.1) | — | — | — |
| C2 dew-point margin | `constraints.dew_margin_K` | 2 | K | ASSUMED | SPEC §5.8 | — | — | — |
| Magnus constants | `constraints.magnus_a`, `constraints.magnus_b_C` | 17.62, 243.12 | –, °C | ASSUMED | SPEC §5.8 C2; reproduce Appendix A's 12.93 °C at 24 °C / 50 % | — | — | — |
| C4 return limit | `constraints.T_tcs_ret_max_C` | 65 | °C | ASSUMED | SPEC §5.8 material limit | — | — | — |
| C5 manifold | `constraints.manifold_ID_m`, `constraints.v_manifold_max_ms` | 0.050, 2.0 | m, m/s | ASSUMED | SPEC §5.8; checked at the return manifold (worst case, D15) | — | — | — |
| C7 speed ranges | `constraints.s_tcs_range`, `s_fws_range`, `s_fan_range` | [0.3, 1], [0.3, 1], [0.1, 1] | – | ASSUMED | SPEC §5.8; s_tcs outside its range raises in `solve_rack` (D20); s_fan = 0 (fans off) is not a violation | — | — | — |
| C3 W-class (default and limits) | `constraints.w_class`, `constraints.w_class_limits_C` | W32; W17 17, W27 27, W32 32, W40 40, W45 45 | °C | LITERATURE | ASHRAE TC 9.9 5th-edition class names carry the maximum facility water supply temperature (SPEC §5.8). Checked by web search against secondary sources only (Upsite Technologies blog; ACHR News), not indexed by OpenAlex or alphaXiv; the ASHRAE text itself was not read. W32 default is an assumption | — | — | — |
| Golden rack inputs | `golden_rack_inputs` | u 1, T_amb 25 °C, RH 0.5, T_fws_set 32 °C, s_tcs 0.76, V_fws_frac 1, R_tim 0.03 K·cm²/W, phi_UA 1, 1 GPU in series | – | ASSUMED | Appendix A design point; s_tcs 0.76 gives 179.5 L/min ≈ the 180 L/min CDU design flow (`scripts/golden_rack.py`) | — | — | — |

Rule (SPEC §7): never tune a parameter to make a test pass without logging the change here with justification and the owner's approval.
