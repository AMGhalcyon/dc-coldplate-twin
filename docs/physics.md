# Physics derivations

> **Reviewed by owner, 2026-12-06.** E1–E6 numerically checked against SPEC Appendix A (CoolProp properties at 40.0 °C). E7–E10 are Day 2.

Equation numbering follows SPEC §5.2. Golden case (Appendix A): one GPU plate, Q = 1400 W, T_in = 35 °C, V = 2.0 L/min, W = L = 60 mm, w_c = 0.30 mm, w_f = 0.20 mm, H_c = 3.0 mm, t_b = 2.0 mm, k_s = 390 W/m·K, Hausen Nu model. PG25 properties fixed at 40.0 °C: ρ = 1009.91 kg/m³, c_p = 3968.65 J/kg·K, k = 0.48584 W/m·K, μ = 1.35301 mPa·s. Fixing them is for this test only; 40 °C is consistent with the mean bulk temperature 35 + 10.48/2 ≈ 40.2 °C. In the model, properties are evaluated at each component's mean bulk temperature (SPEC §6).

---

### E1 — Channel count and geometry

**What it means:** How many parallel channels fit across the plate, and the size of each channel's flow cross-section. D_h is the "equivalent pipe diameter" that lets us reuse pipe-flow correlations for a rectangular slot; α says how square or slot-like the channel is.

**Equation:**
$$N_{ch}=\left\lfloor \frac{W}{w_c+w_f}\right\rfloor,\quad A_{ch}=w_c H_c,\quad D_h=\frac{2w_cH_c}{w_c+H_c},\quad \alpha=\frac{\min(w_c,H_c)}{\max(w_c,H_c)}$$

**Every symbol + unit:** W plate width [m]; w_c channel width [m]; w_f fin (wall) width [m]; H_c channel height [m]; N_ch channel count [–]; A_ch cross-section of one channel [m²]; D_h hydraulic diameter [m]; α aspect ratio, 0 < α ≤ 1 [–].

**Assumptions:** identical, evenly spaced rectangular channels across the full width; no edge margin.

**Sanity check:** w_c = H_c gives α = 1 (square) and D_h = w_c. w_c ≪ H_c gives D_h → 2w_c (parallel plates). Narrower fins at fixed W give more channels.

**Where it shows up in results:** sets velocity, Re and Δp in E2/E10, and the heat-transfer area in E5.

**Golden case:** N_ch = ⌊60/0.5⌋ = **120**; A_ch = 0.3 × 3.0 = 0.9 mm² = 9.0e-7 m²; D_h = 2(0.3)(3.0)/3.3 = **0.54545 mm**; α = 0.3/3.0 = **0.1**.

### E2 — Velocity, Reynolds, Prandtl, Graetz

**What it means:** How fast coolant moves in each channel, and three dimensionless numbers. Re says laminar vs turbulent; Pr compares momentum to heat diffusion in the fluid; Gz says whether the flow has had enough length to become thermally developed (large Gz = still developing).

**Equation:**
$$v=\frac{\dot V_{plate}}{N_{ch}A_{ch}},\quad Re=\frac{\rho v D_h}{\mu},\quad Pr=\frac{c_p\mu}{k},\quad Gz=\frac{D_h}{L}\,Re\,Pr$$

**Every symbol + unit:** V̇_plate volumetric flow through the plate [m³/s]; v mean channel velocity [m/s]; ρ density [kg/m³]; μ dynamic viscosity [Pa·s]; c_p [J/kg·K]; k fluid conductivity [W/m·K]; L flow length [m]; Re, Pr, Gz dimensionless.

**Assumptions:** flow splits equally among channels; properties evaluated at one bulk temperature; unit conversion 1 L/min = 1/60 000 m³/s. Entry lengths at the golden case: hydrodynamic L_hyd ≈ 0.05·Re·D_h ≈ 3.4 mm (≈6 % of L); thermal L_th ≈ 0.05·Re·Pr·D_h ≈ 38 mm (≈63 % of L).

**Sanity check:** doubling flow doubles v and Re but leaves Pr unchanged. Re ≈ 126 ≪ 2000, so laminar equations apply (SPEC regime guard).

**Where it shows up in results:** the regime flag, Nu in E4, Δp in E10.

**Golden case:** V̇ = 2/60 000 = 3.3333e-5 m³/s; v = 3.3333e-5 / (120 × 9.0e-7) = **0.30864 m/s**; Re = 1009.91 × 0.30864 × 0.54545e-3 / 1.35301e-3 = **125.66**; Pr = 3968.65 × 1.35301e-3 / 0.48584 = **11.052**; Gz = (0.54545/60) × 125.66 × 11.052 = **12.626**.

### E3 — Fully-developed laminar friction and Nusselt number

**What it means:** For a long laminar rectangular duct, the friction factor and Nusselt number depend only on the aspect ratio α. These are curve fits to the exact Shah & London solutions. Note the friction factor here is the **Fanning** one.

**Equation:**
$$f_F Re = 24\left(1-1.3553\alpha+1.9467\alpha^2-1.7012\alpha^3+0.9564\alpha^4-0.2537\alpha^5\right)$$
$$Nu_{fd}=8.235\left(1-2.0421\alpha+3.0853\alpha^2-2.4765\alpha^3+1.0578\alpha^4-0.1861\alpha^5\right)$$

**Every symbol + unit:** f_F Fanning friction factor [–] (Darcy f_D = 4 f_F); Nu_fd fully-developed Nusselt number [–]; α aspect ratio [–].

**Assumptions:** laminar, hydrodynamically and thermally fully developed, rectangular cross-section.
- Nu_fd is Shah & London's **Nu_H1**: uniform axial heat flux, peripherally uniform wall temperature. It is *not* the constant-wall-temperature Nu_T, which would give 7.54 and 2.98 at the limits and 5.91 at α = 0.1.
- H1 assumes all four channel walls are heated. With the lid adiabatic (E5) only three are, which is not modelled and likely makes Nu slightly optimistic.
- Fully developed friction is justified: the hydrodynamic entry length (≈3.4 mm) is ≈6 % of L, so the extra developing-flow Δp is small.

**Sanity check (unit tests):** α → 0 gives f_F Re = 24 and Nu = 8.235 (parallel plates). α = 1 gives 14.23 and 3.61 (square duct). Both limits checked numerically: 14.2296 and 3.6102.

**Where it shows up in results:** f_F feeds Δp (E10); Nu_fd is the starting point of E4.

**Golden case (α = 0.1):** f_F Re = **21.176**, so f_F = 21.176 / 125.66 = 0.1685; Nu_fd = **6.7879**.

### E4 — Thermally-developing correction (Hausen form)

**What it means:** Near the channel entrance the thermal boundary layer is thin, so heat transfer is better than the fully-developed value. The Hausen term adds that enhancement, shrinking as Gz falls.

**Equation:**
$$Nu=Nu_{fd}+\frac{0.0668\,Gz}{1+0.04\,Gz^{2/3}},\qquad h=\frac{Nu\,k}{D_h}$$

**Every symbol + unit:** Nu [–]; Gz [–]; h heat-transfer coefficient [W/m²·K]; k fluid conductivity [W/m·K]; D_h [m].

**Assumptions:** Hausen was derived for circular tubes at constant wall temperature, so this is a documented approximation for rectangular channels.
- It gives the **length-averaged** Nu for a thermal-entry problem, i.e. it assumes the velocity profile is already developed. That holds here because Pr ≈ 11: velocity develops ≈11× faster than temperature.
- The correction matters because the thermal entry length (≈38 mm) is ≈63 % of L.
- It adds a constant-wall-temperature correction on top of an H1 (constant-heat-flux) baseline from E3. Mixing boundary conditions like this is an accepted engineering approximation, stated here so it is not hidden. Upgrade option: Lee & Garimella (2006). Selectable in config (`nu_model: hausen | fully_developed`).

**Sanity check:** Gz → 0 gives Nu → Nu_fd. Larger Gz (higher flow or shorter L) raises Nu, so h rises slightly with flow.

**Where it shows up in results:** h sets fin efficiency and R_conv (E5, E6).

**Golden case:** 0.0668 × 12.626 / (1 + 0.04 × 12.626^{2/3}) = 0.84342 / 1.21688 = 0.6931, so Nu = 6.7879 + 0.6931 = **7.4809**; h = 7.4809 × 0.48584 / 0.54545e-3 = **6663.3 W/m²·K**.

### E5 — Fin efficiency and effective area

**What it means:** The fins between channels are cooler at their tip than at their base, so they carry less heat than a perfectly conducting fin would. Fin efficiency η_f is the ratio. A_eff is the wetted area counted as if every part ran at base temperature: channel floor plus two efficiency-weighted side walls.

**Equation:**
$$m=\sqrt{\frac{2h}{k_s w_f}},\quad \eta_f=\frac{\tanh(mH_c)}{mH_c},\quad A_{eff}=N_{ch}L\,(w_c+2\eta_f H_c)$$

**Every symbol + unit:** m fin parameter [1/m]; k_s solid conductivity [W/m·K]; w_f fin thickness [m]; H_c fin height [m]; η_f [–]; A_eff [m²].

**Assumptions:** straight fin, adiabatic tip (at the lid), uniform h, one-dimensional conduction along the fin.

**Sanity check:** k_s → ∞ gives mH_c → 0 and η_f → 1. Taller or thinner fins lower η_f. A_eff ≥ N_ch L w_c always.

**Where it shows up in results:** the denominator of R_conv; why fin geometry is a design lever.

**Golden case:** m = √(2 × 6663.3 / (390 × 0.0002)) = **413.35 m⁻¹**; mH_c = 1.2400; η_f = tanh(1.24)/1.24 = **0.68181**; A_eff = 120 × 0.06 × (0.0003 + 2 × 0.68181 × 0.003) = **0.031614 m²**.

### E6 — Convective and caloric resistance

**What it means:** R_conv is how hard it is to move heat from the fins into the coolant. R_cal is not a conduction resistance at all: it expresses that the coolant itself warms as it carries heat, so it is the coolant temperature rise per watt (referenced to the inlet).

**Equation:**
$$R_{conv}=\frac{1}{hA_{eff}},\qquad R_{cal}=\frac{1}{\dot m c_p}$$

**Every symbol + unit:** R_conv, R_cal [K/W]; ṁ mass flow through the plate [kg/s] = ρ V̇.

**Assumptions:** uniform h over A_eff; all heat enters the coolant, so ΔT_coolant = Q R_cal; R_cal referenced to the inlet is conservative because it adds the full coolant rise (outlet temperature) to the surface temperature.
- How conservative: for an isothermal base, the exact base-to-inlet resistance is 1/(ṁc_p(1 − e^{−NTU})) with NTU = hA_eff/(ṁc_p) = 1.58, which gives 0.00944 K/W. The series sum R_conv + R_cal is 0.01223 K/W, so the model overstates the base-to-inlet rise by ≈3.9 K at 1400 W (≈23 % on these two terms).

**Sanity check:** flow → 0: R_cal → ∞ (coolant heats without limit); R_conv stays finite. Flow → ∞: R_cal → 0, while R_conv keeps falling slowly because the Hausen term grows ≈1.67·Gz^{1/3} (Nu goes from 7.48 to 8.04 when flow doubles). Above Re 2000 the laminar model no longer applies (regime guard). Because laminar h changes only weakly with flow, **the flow-dependence of plate resistance comes mostly from R_cal**.

**Where it shows up in results:** the plate resistance vs flow plot (V10); the junction temperature in E9.

**Golden case:** ṁ = 1009.91 × 3.3333e-5 = **0.033664 kg/s**; R_conv = 1/(6663.3 × 0.031614) = **0.0047471 K/W**; R_cal = 1/(0.033664 × 3968.65) = **0.0074851 K/W**; coolant ΔT = 1400 × 0.0074851 = **10.479 K**.

---

### E7 —
### E8 —
### E9 —
### E10 —
(Day 2.)

## Golden-case hand-calculation check (Appendix A)
All values below were recomputed from E1–E6 with CoolProp properties at 40.0 °C and match Appendix A.

| Quantity | Hand/recomputed | Appendix A |
|---|---|---|
| N_ch | 120 | 120 |
| D_h [mm] | 0.54545 | 0.54545 |
| α | 0.1 | 0.1 |
| v [m/s] | 0.30864 | 0.30864 |
| Re | 125.66 | 125.66 |
| Pr | 11.052 | 11.052 |
| Gz | 12.626 | 12.626 |
| Nu_fd / Nu | 6.7879 / 7.4809 | 6.7879 / 7.4809 |
| h [W/m²·K] | 6663.3 | 6663.3 |
| η_f | 0.68181 | 0.68181 |
| A_eff [m²] | 0.031614 | 0.031614 |
| R_conv [K/W] | 0.0047471 | 0.0047471 |
| R_cal [K/W] | 0.0074851 | 0.0074851 |
| ṁ [kg/s] | 0.033664 | 0.033664 |

Traps: Fanning vs Darcy friction differ by a factor of 4 (E10 uses Fanning, hence the "4×"); L/min → m³/s means dividing by 60 000.
