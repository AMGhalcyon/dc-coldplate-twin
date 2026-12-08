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
| Leakage solver tolerance | `leakage.tol_K` | 1e-9 | K | Owner (D14) | Absolute root tolerance of Brent (brentq `xtol`; fzero TolX scaled to it). Was 1e-6 (SPEC §5.3); tightened 100× in the V9 study | — | — | — |
| Leakage solver iteration cap | `leakage.max_iter` | 100 | – | Owner (D14) | Safety cap only; Brent converges on a valid bracket, so exceeding it means misconfiguration and `leakage` raises. Worst case seen 64 brentq iterations (1e-13 K from runaway; 27 at 1e-6 K). Was 50 (SPEC §5.3) | — | — | — |
| T_j_lim | `T_j_lim_C` | 90 | °C | ASSUMED | design limit | — | — | — |
| CDU approach @design | `cdu_approach_K` | 3.0 | K | ASSUMED | typical 2–5 K | 2–5 | — | — |
| Chiller η_II | `chiller.eta_II` | 0.5 | – | ASSUMED | | — | — | — |
| Chiller ΔT_e | `chiller.dT_evap_K` | 5 | K | ASSUMED | | — | — | — |
| Chiller ΔT_c | `chiller.dT_cond_K` | 10 | K | ASSUMED | | — | — | — |
| Dry cooler fan power | `dry_cooler_fan_power_frac` | 0.025 | – of rated heat | ASSUMED | 2.5 % | — | — | — |
| Electricity price | `electricity_price_usd_per_kWh` | 0.08 | $/kWh | ASSUMED | user-editable | — | — | — |
| Room temperature | `room.T_room_C` | 24 | °C | ASSUMED | | — | — | — |
| Room RH | `room.RH_room_min`, `room.RH_room_max` | 0.20–0.70 | – | ASSUMED | | — | — | — |

Rule (SPEC §7): never tune a parameter to make a test pass without logging the change here with justification and the owner's approval.
