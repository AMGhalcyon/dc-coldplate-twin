# Physics derivations

> **E1–E6: reviewed by owner, 2026-12-06.** **E7–E10: reviewed by owner, 2026-12-07.** **§5.3 leakage: reviewed by owner, 2026-12-08.** All values numerically checked against SPEC Appendix A (CoolProp properties at 40.0 °C).

Equation numbering follows SPEC §5.2. Full references: README "Sources"; properties from CoolProp (Bell et al. 2014). Golden case (Appendix A): one GPU plate, Q = 1400 W, T_in = 35 °C, V = 2.0 L/min, W = L = 60 mm, w_c = 0.30 mm, w_f = 0.20 mm, H_c = 3.0 mm, t_b = 2.0 mm, k_s = 390 W/m·K, Hausen Nu model. PG25 properties fixed at 40.0 °C: ρ = 1009.91 kg/m³, c_p = 3968.65 J/kg·K, k = 0.48584 W/m·K, μ = 1.35301 mPa·s. Fixing them is for this test only; 40 °C is consistent with the mean bulk temperature 35 + 10.48/2 ≈ 40.2 °C. In the model, properties are evaluated at each component's mean bulk temperature (SPEC §6).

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

**What it means:** For a long laminar rectangular duct, the friction factor and Nusselt number depend only on the aspect ratio α. These are curve fits to the exact Shah & London (1978) solutions. Note the friction factor here is the **Fanning** one.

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

**Assumptions:** Hausen (1943) derived this for circular tubes at constant wall temperature (standard form Nu_m = 3.66 + the same term, Gz = (D/L)·Re·Pr, as used here), so this is a documented approximation for rectangular channels.
- It gives the **length-averaged** Nu for a thermal-entry problem, i.e. it assumes the velocity profile is already developed. That holds here because Pr ≈ 11: velocity develops ≈11× faster than temperature.
- The correction matters because the thermal entry length (≈38 mm) is ≈63 % of L.
- It adds a constant-wall-temperature correction on top of an H1 (constant-heat-flux) baseline from E3. Mixing boundary conditions and duct shapes like this is not a published correlation; it is a documented engineering approximation, stated here so it is not hidden. Upgrade option: Lee & Garimella (2006). Selectable in config (`nu_model: hausen | fully_developed`).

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

### E7 — Base conduction + spreading resistance (Lee, Song, Au & Moran 1995)

**What it means:** Heat enters the copper base through the 40 × 40 mm lid footprint but leaves it through the full 60 × 60 mm fin array. On the way it must pass through the base thickness (1-D conduction) and spread sideways (spreading). Lee et al. give a closed form for the resulting temperature rise at the source centre, which is the hottest point. Square areas are swapped for circles of equal area so the axisymmetric solution can be used.

**Equation:**
$$r_1=\sqrt{A_{src}/\pi},\; r_2=\sqrt{A_p/\pi},\; \varepsilon=\frac{r_1}{r_2},\; \tau=\frac{t_b}{r_2},\; Bi=\frac{h_{eff}r_2}{k_s},\; h_{eff}=\frac{1}{R_{conv}A_p}$$
$$\lambda=\pi+\frac{1}{\varepsilon\sqrt\pi},\qquad \Phi=\frac{\tanh(\lambda\tau)+\lambda/Bi}{1+(\lambda/Bi)\tanh(\lambda\tau)}$$
$$\psi_{max}=\frac{\varepsilon\tau+(1-\varepsilon)\Phi}{\sqrt\pi},\qquad R_{base}=\frac{\psi_{max}}{\sqrt\pi\,k_s\,r_1}$$

**Every symbol + unit:** A_src heat-source (lid) footprint [m²]; A_p = W·L plate area [m²]; r_1, r_2 equivalent source and plate radii [m]; t_b base thickness [m]; k_s base conductivity [W/m·K]; h_eff equivalent heat-transfer coefficient on the fin side of the base [W/m²·K]; ε relative source size, τ relative thickness, Bi Biot number, λ eigenvalue approximation, Φ spreading function, ψ_max dimensionless maximum resistance [all –]; R_base [K/W].

**Assumptions:**
- Square source and plate replaced by equal-area discs. The source is centred and has uniform heat flux; the base is isotropic.
- The fin array is lumped into one uniform h_eff over A_p, derived from R_conv (E6). R_cal is deliberately **excluded**: it is a coolant temperature rise, not a surface resistance.
- h_eff is uniform, although the coolant warms along the flow and the local h falls; the non-uniform sink is not modelled.
- λ is Lee et al.'s closed-form approximation of the eigenvalue, not the exact series solution. The independent check is the stretch V14 FE/FV comparison (within 10 %).
- R_base already contains the 1-D term: the ετ part of ψ_max equals t_b/(k_s A_p). Do not add a separate 1-D resistance.
- ψ_max gives the **centre (peak)** temperature, not the source average, so it is conservative for a hot-spot limit.

**Sanity check (V2 unit tests):**
- ε → 1 (source covers the plate): R_base → t_b/(k_s A_p), pure 1-D conduction.
- ε → 0, τ → ∞, Bi → ∞ (with ετ = t_b r_1/r_2² → 0, i.e. the plate grows faster than it thickens): R_base → 1/(π k_s r_1), the centre temperature of a uniform-flux disc on a half-space.
- Φ lies between tanh(λτ) (Bi → ∞, isothermal sink) and coth(λτ) (Bi → 0, adiabatic sink). Here λτ = 0.2356, so 0.231 ≤ Φ ≤ 4.32.
- Better fin-side cooling (higher Bi) lowers Φ and R_base, but weakly. From 0.3 to 3 L/min, R_base falls only 0.012179 → 0.011618 K/W (−4.6 %), while R_cal falls 10×.

**Where it shows up in results:** the largest single resistance in this geometry (8.3× the 1-D value). That makes it the design lever on the plate side: t_b, k_s and source size. It also explains why flow helps T_j less than intuition says.

**Golden case:** h_eff = 1/(0.0047471 × 0.0036) = **58 515 W/m²·K**; r_1 = **22.568 mm**, r_2 = **33.851 mm**; ε = **0.66667**; τ = **0.059082**; Bi = **5.0790**; λ = **3.9879**; Φ = **0.86025**; ψ_max = **0.18400**; R_base = **0.011795 K/W** (1-D part alone: t_b/(k_s A_p) = **0.0014245 K/W**).

### E8 — TIM and junction-to-case

**What it means:** two resistances between the silicon and the cold-plate base. R_jc covers die-to-lid conduction inside the GPU package. R_TIM is the thermal paste or liquid metal between lid and plate; it is specified per unit area, so a larger lid gives a smaller resistance.

**Equation:**
$$R_{TIM}=\frac{R''_{TIM}}{A_{src}},\qquad R_{jc}\ \text{(lumped parameter, assumed)}$$

**Every symbol + unit:** R''_TIM area-specific TIM resistance [K·m²/W]; A_src TIM contact area = lid footprint [m²]; R_TIM, R_jc [K/W].

**Assumptions:**
- TIM fully wets A_src with uniform bond line: no voids, pump-out or ageing.
- R_jc is one lumped number (0.010 K/W, ASSUMED). It hides die-level spreading and hot spots, which are not modelled.
- **Unit trap:** the config stores R''_TIM in **K·cm²/W** (`R_tim_Kcm2W`). Code must multiply by 1e-4 to get K·m²/W, explicitly and in both languages.

**Sanity check:** over the §9 range R''_TIM = 0.01–0.10 K·cm²/W, R_TIM = 0.000625–0.00625 K/W, i.e. 0.9–8.8 K at 1400 W. That is why R''_TIM is sampled as an uncertain parameter.

**Where it shows up in results:** robustness of the T_j constraint (C1) and the Sobol ranking. R_jc is a fixed offset that no cooling decision can change.

**Golden case:** R_TIM = 0.03e-4 / 0.0016 = **0.001875 K/W** (ΔT = 2.625 K); R_jc ΔT = 1400 × 0.010 = **14.0 K**.

### E9 — Junction temperature of one plate (conservative hot-spot estimate)

**What it means:** chip heat flows through the resistances of E6–E8 in series, from junction to coolant inlet. Adding the temperature drops gives the junction temperature.

**Equation:**
$$T_j=T_{in}+Q_{chip}\left(R_{jc}+R_{TIM}+R_{base}+R_{conv}+R_{cal}\right),\qquad T_{in,k+1}=T_{in,k}+\frac{Q_k}{\dot m c_p}\ \text{(plates in series)}$$

**Every symbol + unit:** T_j junction temperature [°C]; T_in plate coolant inlet temperature [°C]; Q_chip chip heat [W], which comes from the leakage coupling (§5.3); Q_k heat of plate k [W]; ṁ [kg/s]; c_p [J/kg·K]; R_plate = R_base + R_conv + R_cal (lid → inlet) [K/W].

**Assumptions:**
- All chip heat goes into the coolant. Parasitic paths to air or board are neglected.
- 1-D series network; properties at the mean bulk temperature of the plate.
- **Conservative two ways** (SPEC §5.2: the two peaks are added as if co-located):
  1. the spreading peak (E7 centre value) is used, not the source average. Not quantified here; the stretch V14 check covers it.
  2. the coolant is taken at its **outlet** temperature (R_cal referenced to the inlet, added in series). The source is centred, so the coolant under the hot spot is near mid-length, about ΔT/2 ≈ 5.2 K cooler than the outlet. The E6 ε-NTU comparison quantifies the same effect differently: for an isothermal base, R_conv + R_cal overstates the base-to-inlet rise by ≈3.9 K. These are two views of one conservatism, not two separate ones.
- Series plates (topology 2): the downstream plate sees the upstream outlet temperature, using the actual upstream heat including leakage.

**Sanity check:** Q → 0 gives T_j → T_in. At fixed properties T_j is linear in Q. Doubling flow mainly halves R_cal; R_conv and R_base drop only a few percent. In topology 2 at 2 L/min per branch, the downstream GPU inlet is 35 + 10.48 = 45.5 °C, so it sits ≈10.5 K hotter than the upstream one before leakage feedback, which adds a little more (§5.3).

**Where it shows up in results:** T_j_max, constraint C1, the leakage feedback (§5.3), and the topology-1 vs topology-2 trade-off.

**Golden case (Q = 1400 W, T_in = 35 °C):**

| Term | R [K/W] | ΔT [K] | Share |
|---|---|---|---|
| R_jc | 0.010 | 14.000 | 28 % |
| R_TIM | 0.001875 | 2.625 | 5 % |
| R_base | 0.011795 | 16.513 | 33 % |
| R_conv | 0.0047471 | 6.646 | 13 % |
| R_cal | 0.0074851 | 10.479 | 21 % |
| **R_total** | **0.035902** | **50.263** | |

R_plate (lid → inlet) = **0.024027 K/W**; T_j = 35 + 50.263 = **85.263 °C**.

### E10 — Plate pressure drop

**What it means:** pressure lost pushing coolant through the plate. It has two parts: viscous friction along the microchannels, and form losses at the inlet/outlet ports and plenums. Laminar friction grows linearly with flow and viscosity, while port losses grow with flow squared and do not depend on viscosity.

**Equation** (Darcy form with the Fanning factor, hence the 4):
$$\Delta p_{plate}=4f_F\frac{L}{D_h}\frac{\rho v^2}{2}+K_{plate}\frac{\rho v_{port}^2}{2},\qquad v_{port}=\frac{\dot V_{plate}}{\pi d_{port}^2/4}$$

**Every symbol + unit:** f_F Fanning friction factor from E3 [–]; L channel length [m]; D_h [m]; ρ [kg/m³]; v channel velocity (E2) [m/s]; K_plate lumped port + plenum loss coefficient referenced to the port velocity [–]; d_port port inner diameter [m]; v_port [m/s]; Δp [Pa].

**Assumptions:**
- Fully developed friction over the whole length L. The hydrodynamic entry is ≈6 % of L; the developing-flow excess (Hagenbach factor; Shah & London (1978) tabulated K_∞ = 0.674 for α → 0 up to 1.43 for α = 1 (their α-polynomial fit gives 0.680 and ≈1.53 instead), times ρv²/2 = 48 Pa) is 32–69 Pa, i.e. 0.9–1.9 % of channel Δp, nearer the low end at α = 0.1. Neglected.
- Channel entry/exit contraction and expansion at the channel velocity are of order ρv²/2 ≈ 48 Pa and are neglected or absorbed in K_plate.
- Flow divides equally between channels; plenum maldistribution is not modelled.
- K_plate = 3.0 and d_port = 6 mm are ASSUMED SPEC defaults, not from a measured plate. Port Δp ∝ d_port⁻⁴, so the diameter is the sensitive one (see assumptions.md).
- Incompressible; properties at the mean bulk temperature.

**Sanity check:**
- Laminar: doubling flow doubles the channel term exactly (unit-tested) and quadruples the port term.
- Warmer coolant lowers the channel term (μ roughly halves from 25 to 55 °C) but not the port term. The port share therefore grows with flow and temperature: 8 % at 0.3 L/min and 40 °C, 37 % at the golden case, 55 % at 3 L/min and 55 °C.
- Fanning/Darcy trap: dropping the factor 4 gives 892 Pa instead of 3567 Pa.

**Where it shows up in results:** branch Δp and the GPU/CPU flow split inside a tray (Day 4), pump work, and the Δp objective of the S1 design sweep. Rough estimate at design flow (≈2.5 L/min per plate, §5.4 reference component Δps): one plate is ≈8.5 % of the TCS loop Δp (ports ≈4 %). Day 4 hydraulics will give the real number.

**Golden case:** f_F = 21.176/125.66 = 0.16852; Δp_channels = 4 × 0.16852 × (60/0.54545) × 1009.91 × 0.30864²/2 = **3566.7 Pa**; v_port = 3.3333e-5/(π × 0.006²/4) = **1.1789 m/s**; Δp_ports = 3.0 × 1009.91 × 1.1789²/2 = **2105.5 Pa** (no Appendix A oracle: K_plate and d_port are assumed); Δp_plate = **5672 Pa**.

### §5.3 — GPU leakage power and the junction-temperature coupling

> Drafted by Claude at owner request, 2026-12-08; reviewed by owner, 2026-12-08. Solver: bracketed Brent with a closed-form runaway test (decisions.md D14). Every number below was recomputed from the code. Implemented in `leakage` (MATLAB `+dcct/leakage.m` with `fzero`, Python `dcct.physics.leakage` with `scipy.optimize.brentq`; both to an absolute tolerance of 1e-9 K).

**What it means:** part of a GPU's power is leakage current, and leakage grows roughly exponentially with silicon temperature. A hotter chip draws more power, which makes it hotter still. The junction temperature (E9) and the GPU power therefore depend on each other and must be solved together. Usually the loop settles a little above the no-feedback answer. If cooling is too weak, it never settles: thermal runaway, where a real GPU would throttle.

**Equation:**
$$P_{leak}(T_j)=f_{leak}\,TDP\,e^{\beta(T_j-T_{ref})},\qquad P_{dyn}=u\,(1-f_{leak})\,TDP,\qquad P_{gpu}=P_{dyn}+P_{leak}(T_j)$$
$$h(T)\equiv T-T_{in}-R_{total}\,P_{gpu}(T)=0,\qquad \kappa(T)\equiv\beta\,P_{leak}(T)\,R_{total}$$

**Every symbol + unit:** TDP GPU thermal design power [W]; u utilisation [–]; f_leak leakage fraction of TDP at T_ref [–]; β leakage temperature coefficient [1/K]; T_ref reference junction temperature [°C]; T_j junction temperature [°C]; T_in plate inlet temperature [°C]; R_total junction → inlet resistance from E9 [K/W]; P_dyn, P_leak, P_gpu [W]; κ loop gain [–]; T*, T_in,runaway [°C].

Source: exponential form adapted from Zapater et al. (DATE 2013). Their server-level fit (2 × SPARC T3) is P_leak = C + k₂·e^(k₃T) with k₃ = 0.0475 /°C. This model drops the constant C and normalises to TDP; f_leak, β and T_ref are not from the paper, and β = 0.012 K⁻¹ is ≈4× shallower than their k₃.

**When a steady state exists (exact):**
- h′(T) = 1 − κ(T) and h″(T) = −β·κ(T) < 0, so h is concave. Its maximum is where κ = 1:
  $$T^{*}=T_{ref}+\frac{1}{\beta}\ln\frac{1}{\beta\,R_{total}\,f_{leak}\,TDP}$$
- At T*, R_total·P_leak = 1/β, so h(T*) = T* − T_in − R_total·P_dyn − 1/β. Since h(T_in) = −R_total·P_gpu(T_in) < 0 and h → −∞ as T → ∞, a root exists if and only if h(T*) ≥ 0:
  $$\text{steady state}\iff h(T^{*})\ge 0\iff T_{in}\le T_{in,runaway}=T^{*}-R_{total}\,P_{dyn}-\frac{1}{\beta}$$
- If h(T*) > 0 there are two roots. The lower one (T_j < T*, κ < 1) is the stable operating point. The upper one (above T*, κ > 1) is unstable: a perturbation either falls back to the lower root or runs away.
- **κ ≥ 1 does not mean "no steady state".** κ > 1 at every temperature above T*, including the unstable upper root, even when a stable solution exists below. A solver that checks κ at its current iterate therefore false-alarms whenever an iterate lands above T*. That is exactly why the original fixed-point loop's per-step κ check reported runaway for β = 1/K, T_in 35 °C, R 0.036 K/W, which has a stable steady state (T_j 77.85 °C, κ 0.006). The correct test is h(T*) ≥ 0, a property of the parameters, not of an iterate.
- At h(T*) = 0 the two roots merge at T* (κ = 1, dT_j/dT_in infinite, marginally stable). `leakage` treats this boundary as runaway (T_in ≥ T_in,runaway). Within a few ulps below the threshold, the closed form and the solver round differently and the root can come out with κ ≥ 1; `leakage` also raises runaway then. So κ < 1 strictly, and the gain is finite, at every returned root.
- Runaway is a physical outcome, not a numerical failure. `leakage` checks it in closed form before any solve, raises `ThermalRunawayError` / `dcct:leakage:thermalRunaway`, and returns T_in,runaway as a margin diagnostic. `solve_rack_batch` flags runaway (runaway = true) from this test alone and never crashes (D11).
- Without feedback (β·f_leak = 0) there is no runaway (T_in,runaway = ∞), and T_j = T_in + R_total(P_dyn + f_leak·TDP). With f_leak = 0 this is T_in + u·TDP·R_total. With β = 0 the leakage is constant at f_leak·TDP.

**How it is solved (D14):** if a steady state exists, h(T_in) < 0 < h(T*) brackets exactly the stable root. Brent's method (`brentq` / `fzero`) finds it to 1e-9 K. Convergence on a valid bracket is guaranteed, so non-convergence can only mean a misconfigured `max_iter`, and it raises.

**Assumptions:**
- Exponential empirical leakage model. f_leak = 0.15, β = 0.012 K⁻¹ and T_ref = 85 °C are ASSUMED and sensitivity-tested (assumptions.md).
- Leakage depends on the junction temperature only. The die is taken as isothermal at T_j, the E9 hot-spot value.
- **Stacked conservative biases (two biases, amplified by leakage feedback):** leakage is evaluated at the peak temperature, which already includes the Lee spreading bias (E7, D12) and the co-located hot-spot assumption (E9). Both raise T_j directly; through the leakage they also raise P_gpu, which raises T_j further. At the golden case (T_in 35 °C, u = 1):

  | Bias | ΔT_j [K] | ΔP_leak [W] |
  |---|---|---|
  | Lee vs exact series | +4.2 | +10.4 |
  | Co-located hot spot (R_cal/2) | +5.7 | +13.9 |
  | Both | +9.8 | +23.4 |

  The Lee bias is 3.9 K before feedback and 4.2 K after it. The figures above are relative to an exact-spreading, mid-length-coolant estimate. The combined effect is slightly less than 4.2 + 5.7 K because the leakage feedback makes T_j convex in R_total.
- Dynamic power is linear in u and independent of temperature. CPUs have no leakage model (constant power × u).
- R_total is held fixed during the solve, with properties fixed by the caller. The coupling to coolant properties is handled by the outer solver (§6).

**Sanity check:**
- At u = 1 and T_j = T_ref: P_gpu = (1 − f)TDP + f·TDP = TDP exactly (unit-tested).
- Feedback gain: dT_j/dT_in = 1/(1 − κ), returned as `feedback_gain` and checked by finite difference. At the golden plate κ ≈ 0.09, and T_j rises 10.93 then 11.08 K per 10 K of inlet (T_in 25 → 35 → 45 °C), so the gain is about 1.09–1.12.
- Runaway thresholds at u = 1, properties at 40 °C:

  | Plate flow | R_total [K/W] | T* [°C] | T_in,runaway [°C] |
  |---|---|---|---|
  | 2 L/min (golden) | 0.035902 | 285.2 | **159.2** |
  | 0.3 L/min | 0.078988 | 219.5 | **42.2** |

  At 0.3 L/min, T_in 35 °C has a steady state (T_j 182 °C) and 45 °C runs away (unit-tested). The threshold is also tested to ±1e-6 K at three (flow, u) pairs.
- V13 (D14): on the grid of 0.5–3 L/min, T_in 15–55 °C and u 0.3–1, every point has its root in the bracket, κ < 1 at the root (κ ≤ 0.34), and |h(T_j)| ≤ 1e-8 K.

**Where it shows up in results:**
- GPU power, and hence P_IT and P_total.
- The leakage-vs-chiller interior optimum in T_fws_set (headline insight 4, hypothesis H2).
- Raises T_j, which tightens C1.
- Adds to the downstream inlet temperature in topology 2.
- T_in,runaway gives the runaway margin for the dataset and the optimizer.

**Golden case (u = 1, TDP 1400 W, same plate, properties at 40 °C; T* = 285.2 °C, T_in,runaway = 159.2 °C):**

| T_in [°C] | T_j [°C] | P_gpu [W] | P_leak [W] | κ | 1/(1 − κ) |
|---|---|---|---|---|---|
| 25 | 74.359 | 1374.8 | 184.8 | 0.0796 | 1.087 |
| 35 | 85.289 | 1400.7 | 210.7 | 0.0908 | 1.100 |
| 45 | 96.365 | 1430.7 | 240.7 | 0.1037 | 1.116 |

These match Appendix A: 74.36 / 85.29 / 96.36 °C, 1374.8 / 1400.7 / 1430.7 W, κ ≈ 0.08–0.10. The equations and golden values are unchanged from the fixed-point formulation; only the solution method changed (D14).

## Golden-case hand-calculation check (Appendix A)
All values below were recomputed from E1–E10 with CoolProp properties at 40.0 °C and match Appendix A.

**Hand calculation, 2026-12-07** (reviewed by owner). It started from the Appendix A inputs and the four 40 °C property values above, used no project code, and rounded every intermediate step to 5 significant figures as on paper. Worst deviation from Appendix A: **0.0085 %** (R_base), well inside the 0.1 % tolerance; T_j = 85.261 °C vs 85.263 °C. Paper tip: compute ε = √(A_src/A_p) = 2/3 exactly instead of r_1/r_2 from rounded radii (0.66669); with exact ε, R_base and T_j match Appendix A exactly (85.263 °C), and the worst remaining deviation is Gz at 0.0079 %.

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
| R_base, 1-D only [K/W] | 0.0014245 | 0.0014245 |
| R_base, 1-D + spreading [K/W] | 0.011795 | 0.011795 |
| R_TIM [K/W] | 0.001875 | 0.001875 |
| R_plate, lid → inlet [K/W] | 0.024027 | 0.024027 |
| R_total, junction → inlet [K/W] | 0.035902 | 0.035902 |
| **T_j [°C]** | **85.263** | **85.263** |
| Coolant ΔT [K] | 10.479 | 10.479 |
| Δp channels [kPa] | 3.5667 | 3.5667 |
| Δp ports [kPa] | 2.1055 | — (not in Appendix A; K_plate, d_port assumed) |

Traps: Fanning vs Darcy friction differ by a factor of 4 (E10 uses Fanning, hence the "4×"); L/min → m³/s means dividing by 60 000.
