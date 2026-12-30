# Physics derivations

Project owner: Anish Gangavaram. 'Owner' below means him.

> **E1–E6: reviewed by owner, 2026-12-06.** **E7–E10: reviewed by owner, 2026-12-07.** **§5.3 leakage: reviewed by owner, 2026-12-08.** **Day 5 (§5.1 addendum, §5.5–§5.8, §6): drafted with AI assistance at owner request, owner-approved 2026-12-11. Day 5 hand energy balance: done by the owner.** All values numerically checked against SPEC Appendix A (CoolProp properties at 40.0 °C).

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

> Drafted with AI assistance at owner request, 2026-12-08; reviewed by owner, 2026-12-08. Solver: bracketed Brent with a closed-form runaway test (decisions.md D14). Every number below was recomputed from the code. Implemented in `leakage` (MATLAB `+dcct/leakage.m` with `fzero`, Python `dcct.physics.leakage` with `scipy.optimize.brentq`; both to an absolute tolerance of 1e-9 K).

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
- The interior optimum in T_fws_set, where fans balance leakage (headline insight 4, hypothesis H2; D42).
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

### §5.4 — TCS hydraulics: component Δp, tray flow split, pump

> Drafted with AI assistance at owner request, 2026-12-08; reviewed by owner, 2026-12-08; FWS pump decided by owner 2026-12-08 (D17). Review fixes: C5 at the sizing point, the FWS pump sizing (decided, D17), the mass-conserving split for Day 5, the equal-property caveat on the topology-2 split, and "run-out flow" / "sizing point" wording. Implemented in `hydraulics` (`lpm_to_m3s`, `component_dp`, `plate_dp`, `branch_network`, `rack_components_dp`, `system_dp`), `pump` (`size_pump`, `pump`, `pump_operating_point`) and `branch_thermal`. MATLAB uses `fzero` and Python `scipy.optimize.brentq`, both to 1e-15 m³/s (decisions.md D15, D16). Unless a temperature is stated, every number below was recomputed from the code with PG25 at 40 °C.

**What it means:**
- The TCS pump drives coolant round a closed loop: rack manifolds, the CDU heat exchanger, a filter, and 18 identical trays in parallel.
- Inside a tray the flow divides between the GPU branches and one CPU branch.
- The pump settles at the flow where its pressure rise equals the loop's pressure drop: the operating point.
- Slowing the pump moves that point along the affinity laws. How the flow divides decides how much coolant each GPU plate gets, and so its R_cal and T_j.

**Every symbol + unit:**
- V̇ flow [m³/s] (L/min at I/O only); Δp pressure drop or rise [Pa]; μ dynamic viscosity [Pa·s]; ρ density [kg/m³].
- n, m flow and viscosity exponents [–]; s pump speed fraction s_tcs [–] (s_fws for the FWS pump); V_fws_frac FWS flow as a fraction of 150 L/min [–].
- a0 shut-off pressure at s = 1 (Δp at zero flow) [Pa]; a2 pump-curve coefficient [Pa·s²/m⁶]; η pump efficiency [–]; η_mot motor + VFD efficiency [–]; W electrical pump power [W].
- Sizing point (V̇_sp, Δp_sp): the flow and system Δp the pump is sized for at s = 1, 2.0 L/min/kW = 240 L/min. It is **not** the CDU design point of SPEC §5.5 (1.5 L/min/kW = 180 L/min).
- n_s GPUs in series (`gpus_in_series`); n_br = N_gpu/n_s GPU branches per tray; N_cpu CPU plates per tray; N_tray trays.
- x flow per GPU branch [m³/s]; y CPU-branch flow [m³/s].

**Lumped components (SPEC §5.4 table):**
$$\Delta p_i(\dot V)=\Delta p_{ref,i}\left(\frac{\dot V}{\dot V_{ref,i}}\right)^{n_i}\left(\frac{\mu}{\mu_{ref}}\right)^{m_i}\left(\frac{\rho}{\rho_{ref}}\right)^{1-m_i}$$
- Fixed geometry gives Δp = ρv²·F(Re) with Re = ρvD/μ. The local exponents are n = 2 + d ln F/d ln Re and m = −d ln F/d ln Re, so n + m = 2. A test enforces this.
- n = 2, m = 0 is the form-loss limit (fittings, QDs).
- n = 1.75, m = 0.25 is Blasius turbulent friction (f ∝ Re^−1/4).
- n = 1, m = 1 is laminar friction (f ∝ Re^−1).
- Values: the CDU HX has n = 1.8, m = 0.2 (owner, D18). Tray piping, manifolds and the filter have n = 2, m = 0 (ASSUMED).
- The same scaling gives the density factor (ρ/ρ_ref)^(1−m), which is modelled (owner, D19). μ_ref and ρ_ref are the loop fluid at `T_mu_ref_C` = 40 °C, where the Δp_ref values hold. For PG25 it is +0.7 % at 25 °C, −1.1 % at 60 °C and −2.4 % at 80 °C for the n = 2 components (ρ^0.8 for the HX); it vanishes at the laminar limit (m = 1). Δp_sys moves by less (+0.6 % / −1.0 % / −2.1 % at 180 L/min), because the plates already carry ρ.
- The plates carry their own μ and ρ dependence through E10.
- Sizing is at `pump.T_size_C` = 40 °C = T_mu_ref, where μ/μ_ref = ρ/ρ_ref = 1, so neither m nor the density factor changes the sizing point.

**Plate Δp at fixed properties (from E10):** substituting f_F = (f_F Re)/Re and Re = ρvD_h/μ into E10 gives
$$\Delta p_{plate}=a\,\dot V+b\,\dot V^2,\qquad a=\frac{2\,(f_FRe)\,\mu L}{D_h^2\,N_{ch}A_{ch}}>0,\qquad b=\frac{K_{plate}\,\rho}{2A_{port}^2}\ge 0$$
This is linear (laminar channels) plus quadratic (ports). It is zero at zero flow and strictly increasing.

**Tray flow split.** Plates in series carry the same mass flow and their Δp adds; with mixed properties, plate k sees V̇·(ρ_1/ρ_k) (see Series plates). Branches in parallel share one Δp and their volume flows add:
$$\Delta p_{gpu}(x)=\sum_{k=1}^{n_s}\Delta p_{plate,k}(x),\qquad \Delta p_{cpu}(y)=\sum_{k=1}^{N_{cpu}}\Delta p_{plate,k}(y),\qquad n_{br}\,x+y=\dot V_{tray},\qquad \Delta p_{gpu}(x)=\Delta p_{cpu}(y)$$
Eliminating y leaves one equation in x on [0, V̇_tray/n_br]:
$$g(x)=\Delta p_{gpu}(x)-\Delta p_{cpu}(\dot V_{tray}-n_{br}x)=0$$
- **Existence and uniqueness.** Each Δp_plate is zero at zero flow and strictly increasing. So g is strictly increasing, with g(0) = −Δp_cpu(V̇_tray) < 0 and g(V̇_tray/n_br) = Δp_gpu(V̇_tray/n_br) > 0. Exactly one root exists, and the bracket is valid for any tray flow.
- **Hand-checkable cases** (n_br = 4, n_s = 1, N_cpu = 2):
  - Linear plates (b = 0): a·x = 2a·y gives x = 2y, so x = V̇/4.5.
  - Quadratic plates: b·x² = 2b·y² gives x = √2·y, so x = V̇/(4 + 1/√2).
  - The real mixed law has x/y between √2 and 2. At the sizing point (13.33 L/min per tray): x = 2.89 L/min, y = 1.76 L/min, x/y = 1.64.
  - Topology 2 (n_s = 2): at equal properties, the two GPU branches and the CPU branch are three identical 2-plate branches, so each carries V̇/3 whatever the plate law.
  - In operation the branches run at different temperatures. μ of PG25 falls 22 % between 35 and 45 °C, so the hotter GPU branches have lower laminar Δp and take a little more than V̇/3, and the CPU branch a little less.
  - All the cases above hold at equal properties, which is how the Day 4 tests run (40 °C).

**System curve.** The trays are identical and in parallel, so each carries V̇/N_tray at the same Δp (SPEC §4):
$$\Delta p_{sys}(\dot V)=\Delta p_{man}(\dot V)+\Delta p_{HX}(\dot V)+\Delta p_{filt}(\dot V)+\Delta p_{tray}(\dot V/N_{tray})+\Delta p_{gpu}\big(x(\dot V/N_{tray})\big)$$

**Pump curve (affinity laws).**
- For a centrifugal pump, similar operating points at speed fraction s satisfy V̇ ∝ s, Δp ∝ s² and shaft power ∝ s³.
- Map a quadratic fit at full speed, Δp₁(V̇) = a0 − a2·V̇², by V̇ → V̇/s and Δp → s²·Δp:
$$\Delta p_{pump}(\dot V,s)=s^2\left[a_0-a_2\left(\frac{\dot V}{s}\right)^2\right]=a_0s^2-a_2\dot V^2$$
- The loop is closed, so there is no static head.
- Similar points share an efficiency, so η depends on V̇/s alone:
$$\eta=\max\!\left(\eta_{max}\left[1-\left(\frac{\dot V/s-\dot V_{BEP}}{\dot V_{BEP}}\right)^2\right],\ \eta_{min}\right),\qquad W=\frac{\dot V\,\Delta p}{\eta\,\eta_{mot}}$$
- η_mot = η_motor·η_VFD = 0.841 × 0.95 = 0.799 ≈ 0.80, sourced (rated load) (owner, D18). It is held constant, so part-load losses are not modelled. The drive alone drops to 0.92 at 50 % load (0.77 combined, s ≈ 0.8); motor part-load is not in the sources, so the real value is lower still and low-load W is optimistic.
- **Known limitation (owner, D18):** a real small pump loses efficiency at low speed, which affinity scaling does not capture. Review C's Sârbu–Borza estimate for the TCS pump is +1.5 % W at s = 0.76 (180 L/min, 40 °C) and +7.4 % at s = 0.3. The correction was declined, so low-speed W is optimistic.

**Sizing (`size_pump`).** Two conditions at s = 1 fix the two coefficients:
- the curve passes through the sizing point (V̇_sp, Δp_sp = Δp_sys(V̇_sp));
- the shut-off pressure (Δp at zero flow) is 1.3·Δp_sp.

$$a_0=1.3\,\Delta p_{sp},\qquad a_2=\frac{a_0-\Delta p_{sp}}{\dot V_{sp}^2}=\frac{0.3\,\Delta p_{sp}}{\dot V_{sp}^2}$$
- With Q_sp = 18·(4·1400 + 2·300) + 8400 = 120 kW, the sizing flow is V̇_sp = 2.0 L/min/kW × 120 kW = 240 L/min, and Δp_sp = 153.9 kPa.
- This gives a0 = 200.1 kPa and a2 = 2.886e9 Pa·s²/m⁶.
- The run-out (free-delivery) flow, where the pump Δp falls to zero, is s·√(a0/a2) = s·V̇_sp·√(1.3/0.3), i.e. 500 L/min at s = 1.
- V̇_BEP = V̇_sp (ASSUMED; owner-approved and re-confirmed, D18). Over C7 speeds and T_tcs_sup 17–80 °C, V̇/s is 0.86–1.04 × V̇_BEP for topology 1 and 0.71–0.99 × V̇_BEP for topology 2.
- The code still names the sizing point `V_design_m3s`, `dp_design_Pa` and `Q_design_W`.

**Operating point (`pump_operating_point`).**
- F(V̇) = a0·s² − a2·V̇² − Δp_sys(V̇) is strictly decreasing (falling pump curve, rising system curve), so the root is unique. F(0) = a0·s² > 0.
- Upper bracket: V̇_up solves a0·s² − a2·V̇² = Δp_man + Δp_HX + Δp_filt + Δp_tray, the operating point without plates. Since Δp_gpu ≥ 0, F(V̇_up) = −Δp_gpu < 0.
- The plate-free point itself is a bracketed root on [0, run-out flow].
- This bracket is much tighter than [0, run-out flow]; at s = 1 the upper end is 246 vs 500 L/min (40 °C). Trial flows therefore stay near the operating flow and, inside C7, never trip the plate turbulence guard (D8, D15; for speeds outside C7, see D15's Day 5 items).

**V8 (affinity check).** Suppose the system curve is pure quadratic, Δp_sys = c·V̇². This holds with quadratic plates, n = 2 everywhere, and fixed properties.
- Sizing gives c = Δp_sp/V̇_sp². Then a0·s² − a2·V̇² = c·V̇² gives
$$\dot V=s\sqrt{\frac{a_0}{a_2+c}}=s\sqrt{\frac{1.3\,\Delta p_{sp}}{(0.3+1)\,\Delta p_{sp}/\dot V_{sp}^2}}=s\,\dot V_{sp}$$
- So V̇/s = V̇_sp = V̇_BEP and η = η_max at every speed.
- Δp = c·s²·V̇_sp², hence W(s) = s³·W(1). Measured deviation: 2.2e-16 relative (1 ulp) over s = 0.3…1.0.
- The real system has a linear laminar term (a > 0) and n = 1.8 at the HX. At low flow these give more Δp than c·V̇² would, so the flow falls below s·V̇_sp: 66.7 instead of 72 L/min at s = 0.3 (−7.4 %). Affinity laws hold for the pump, not for this system (SPEC §18 Q5).

**Series plates (`branch_thermal`, E9 series rule).** T_in,k+1 = T_in,k + Q_k/(ṁ·c_p,k), with one ṁ for the whole series.
- GPU plates: Q_k = P_gpu from §5.3, solved at the plate's own inlet temperature. A downstream GPU therefore sees pre-heated coolant, runs hotter and leaks more (H4).
- CPU plates: Q_k = u·P_cpu.
- One mass flow passes through the series: ṁ = ρ_1·V̇_br, where V̇_br (x for a GPU branch, y for the CPU branch) is the branch volume flow at the first plate's density ρ_1. Plate k therefore sees V̇_k = V̇_br·(ρ_1/ρ_k), in both the Δp sum and the rise.
- Each plate then satisfies Q_k = ṁ·c_p,k·(T_out,k − T_in,k) with its own c_p. This is tested to 1e-12 with fluids at 30 and 60 °C.
- The error this prevents comes from ρ, not c_p. Giving every plate the same V̇_br makes ṁ_k = ρ_k·V̇_br drift along the branch. At 30 and 60 °C (review B):
  - The second plate's rise is too large by ρ_1/ρ_2 − 1 = 1.65 % in the CPU branch, and by 1.69 % in the GPU branch, whose leakage also shifts Q_2.
  - The branch energy balance |ΣQ − ṁ_1·Σc_p,k·ΔT_k|/ΣQ is off by 0.83 %.
- When the properties are equal, V̇_k = V̇_br exactly, because the ratio is formed first and ρ/ρ = 1.

**Sizing point and operating points (PG25 at 40 °C, pump sized on topology 1):**

| Component at the 240 L/min sizing point | Δp [kPa] |
|---|---|
| Rack manifolds | 15.00 |
| CDU HX (TCS side) | 67.14 |
| Filter/strainer | 17.78 |
| Tray piping + QDs (13.33 L/min) | 44.44 |
| Plates (one GPU branch = CPU branch) | 9.56 (6.2 %) |
| **Total** | **153.92** |

| s | Topology 1: V̇ [L/min], Δp [kPa], W [W] | Topology 2: V̇ [L/min], Δp [kPa], W [W] |
|---|---|---|
| 0.3 | 66.7, 14.4, 31 | 59.0, 15.2, 30 |
| 0.5 | 115.4, 39.4, 146 | 105.4, 41.1, 141 |
| 1.0 | 240.0, 153.9, 1184 | 224.2, 159.8, 1153 |

W uses η_mot = 0.80 (D18).

In topology 2 the series GPU plates double the GPU-branch Δp. The loop flow therefore falls (224 vs 240 L/min at s = 1), but each GPU plate carries a larger share: 4.15 vs 2.89 L/min.

**Where it enters the model:**
- **Pump power:** W_pump,tcs enters P_cool.
- **Loop flow:** V̇_tcs sets R_cal in every plate and C_tcs in the CDU (§5.5).
- **Branch flows:** they set each plate's T_j and Re (C6).
- **Manifold velocity (C5) at the sizing point:** the sizing point violates C5.
  - At 240 L/min through the 50 mm manifold (ASSUMED, SPEC §5.8):
    $$v=\frac{\dot V}{\pi D^2/4}=\frac{0.004}{1.963\times10^{-3}}=2.04\ \text{m/s}>2.0\ \text{m/s}$$
  - C5 allows at most 235.6 L/min, so topology 1 is flagged above s ≈ 0.983 (40 °C). Topology 2 stays below the limit (224 L/min at s = 1).
  - **C5 depends on temperature.** Lower viscosity and density mean less loop Δp, so more flow at the same speed (topology 1, s = 1, supply manifold):

    | T_tcs_sup | V̇ at s = 1 | Manifold velocity | Flagged above |
    |---|---|---|---|
    | 25 °C | 234.0 L/min | 1.99 m/s | never |
    | 40 °C | 240.0 L/min | 2.04 m/s | s ≈ 0.983 |
    | 60 °C | 245.8 L/min | 2.09 m/s | s ≈ 0.960 |

  - **The return manifold is the worst case.** It carries the same ṁ at the hotter, lower-density return temperature, so its velocity is 0.35–0.49 % higher than the supply's at s = 1 and the 120 kW design heat (less at u < 1). There topology 1 is flagged above s ≈ 0.979 (40 °C) and 0.956 (60 °C). C5 is checked on the return manifold (Day 5).
  - This is not a code bug: the C5 flag catches it, and the manifold diameter is not changed to make it pass (CLAUDE.md rule 3; decisions.md D15).
- **Topology:** the comparison between the two topologies (hypothesis H4).

**FWS pump (SPEC §5.4; owner decision D17; `fws_system_dp`, `size_fws_pump`, `fws_operating_point`):**
- "Same structure" as the TCS pump, with a single quadratic system curve: Δp_sys = c·V̇², c = 150 kPa/(150 L/min)² (ASSUMED). Pump efficiency parameters are the TCS pump's (ASSUMED). η_mot is the TCS value (LITERATURE): the FWS shaft power at the sizing point is 0.003 m³/s × 216 kPa/0.65 = 1.0 kW, the same 1.1 kW motor size as the TCS pump.
- **Sizing point 180 L/min (1.2 × 150) at Δp_sp = 150 kPa × 1.2² = 216 kPa** (owner). SPEC §9 samples V_fws_frac up to 1.2, so the pump reaches it at s_fws = 1.
  - a0 = 1.3 × 216 kPa = 280.8 kPa; a2 = 0.3·Δp_sp/V̇_sp² = 7.2e9 Pa·s²/m⁶.
  - Run-out flow at s = 1: √(a0/a2) = 180·√(13/3) = 374.7 L/min.
  - V̇_BEP,fws = V̇_sp = 180 L/min (owner; replaces the 150 L/min of the earlier draft).
- **Speed for a given flow.** The flow V̇ = V_fws_frac × 150 L/min is the decision variable, so the speed is solved for. The V8 argument above applies exactly, since c = Δp_sp/V̇_sp²:
$$a_0s^2-a_2\dot V^2=c\,\dot V^2\ \Rightarrow\ s_{fws}=\dot V\sqrt{\frac{a_2+c}{a_0}}=\dot V\sqrt{\frac{(0.3+1)\,\Delta p_{sp}/\dot V_{sp}^2}{1.3\,\Delta p_{sp}}}=\frac{\dot V}{\dot V_{sp}}=\frac{V_{fws,frac}}{1.2}$$
  - This is closed form, so no root find is needed.
  - V̇/s = V̇_sp = V̇_BEP, so η = η_max at every flow, and Δp = c·V̇² gives W = c·V̇³/(η_max·η_mot) ∝ V_fws_frac³.
  - W = 0.0025 m³/s × 150 kPa/(0.65 × 0.80) = 721.2 W at 150 L/min, and 721.2 × 1.2³ = 1246.2 W at 180 L/min (η_mot = 0.80, D18).
  - Measured: W/W(1.0) matches V_fws_frac³ to 2.2e-16 relative over V_fws_frac = 0.4…1.2.
- **C7 range check.** Over SPEC §9's V_fws_frac = 0.4…1.2, s_fws = 1/3…1, inside C7's s_fws ∈ [0.3, 1] (owner, D17). A flow outside that range returns s_fws outside C7; it is flagged on Day 5, not raised.

**Day 5 trap: conserve mass, not volume, in the split.**
- `branch_network` solves n_br·x + y = V̇_tray, where x and y are measured at their own first plate's ρ. Mass is already conserved within each branch (Series plates). Across branches the sum is exact only while every branch's first plate has the same ρ, as in the Day 4 tests at 40 °C.
- With lagged per-branch properties, ρ of PG25 differs by 0.43–0.64 % per 10 K (20–70 °C). Then n_br·ρ_gpu,1·x + ρ_cpu,1·y no longer equals ṁ_tray, and the V5 energy balance at 10⁻⁶ fails.
- Day 5 fix:
  1. Conserve mass: n_br·ṁ_gpu + ṁ_cpu = ṁ_tray. Convert to V̇ = ṁ/ρ with each plate's own ρ only when evaluating that plate's Δp.
  2. Mix the tray return by enthalpy:
     $$T_{mix}=\frac{\sum_i \dot m_i\,c_{p,i}\,T_i}{\sum_i \dot m_i\,c_{p,i}}$$
- **Simpler equivalent for the split.** All branches start at the same supply temperature. If x and y are measured at the tray-inlet density ρ_in instead of each first plate's mean-temperature density, then $n_{br}x+y=\dot V_{tray}$ conserves mass exactly. Each plate then gets $\dot V_k=\dot V_{br}\,\rho_{in}/\rho_k$. This is equivalent to conserving ṁ, with one less concept to explain.
- **The same problem exists at loop level.** At design heat V̇_tcs changes by 0.35–0.65 % between supply and return (25–60 °C supply, 246 down to 180 L/min). If one function forms ṁ from ρ(T_sup) and another from ρ(T_mean), V5 at 10⁻⁶ fails for the same reason.
  - ṁ_tcs is the primary loop variable.
  - V̇_tcs is reported at T_tcs_sup, the pump's location (the CDU pump discharges into the supply manifold, SPEC §4), and that V̇ is used for the pump curve and the lumped components.
- **Implemented on Day 5 (decisions.md D20 item 5)** with the simpler equivalent: `fluids["sup"]` = props at T_tcs,sup; x and y are measured at ρ_sup; plate k gets V·ρ_sup/ρ_k; `rack_components_dp` converts V·ρ_sup/ρ_tcs; the tray return is mixed by enthalpy (§6).

### §5.1 addendum — Enthalpy and the caloric c_p (D20)

> Drafted with AI assistance at owner request (2026-12-11). Equations and numbers independently cross-checked; owner-approved. Owner decision 2026-12-10 (decisions.md D20 item 1). Implemented in `enthalpy`, `enthalpy_inv`, `cp_mean`, `props_mean` (MATLAB `+dcct/*.m`, Python `dcct.physics.props`). Every number below was recomputed from the code.

**What it means:** every component adds or removes heat, and its outlet temperature must be consistent with that heat to round-off, or the loop energy balance (V5) cannot close at 1e-6. With c_p evaluated at each component's own mean temperature, the plates and the CDU disagreed by up to 2.5e-5 relative. Working in enthalpy fixes this: heat changes h, and temperature is read back from h.

**Every symbol + unit:** T temperature [°C]; T_i, c_i the property-table nodes (0.5 °C apart) [°C], [J/(kg·K)]; s_i = (c_{i+1} − c_i)/ΔT slope of c_p in interval i [J/(kg·K²)]; h specific enthalpy, h(0 °C) = 0 [J/kg]; H_i = h(T_i) [J/kg]; Q heat [W]; ṁ mass flow [kg/s]; c̄p secant c_p [J/(kg·K)].

**Equations:** the tables interpolate c_p linearly (SPEC §5.1), so h is its exact integral, quadratic in each interval:
$$h(T)=H_i+c_i\,d+\tfrac12 s_i\,d^2,\quad d=T-T_i,\qquad H_{i+1}=H_i+\tfrac12(c_i+c_{i+1})\,\Delta T,\ H_0=0$$
Inverse, with e = h − H_i (the cancellation-free root of ½s_i d² + c_i d − e = 0, valid for s_i of either sign):
$$T=T_i+\frac{2e}{c_i+\sqrt{c_i^2+2s_ie}}$$
Interval: the last i with T_i ≤ T (or H_i ≤ h), capped at the last interval so the table's top node is inside; h is strictly increasing because c_p > 0. Secant:
$$\bar c_p(T_a,T_b)=\frac{h(T_b)-h(T_a)}{T_b-T_a}\quad(\bar c_p=c_p(T_a)\text{ if }T_a=T_b)$$

**How it is used:**
- Every outlet: T_out = h⁻¹(h(T_in) ± Q/ṁ) (plates, tray mix, Q_other, CDU both sides, TCS and FWS pump heat, dry cooler, trim).
- c̄p only in caloric terms: R_cal = 1/(ṁ c̄p) (E6/E9, field `cp_cal`) and the ε-NTU capacity rates C = ṁ c̄p. ρ, k, μ and Pr stay at the component's mean temperature (`props_mean`).
- Out of table (0–80 °C) on any pass: `PropertyRangeError(ValueError)` / `dcct:props:outOfRange`; never clamped or extrapolated.

**Size of the effect:** PG25 is nearly linear here: over the golden CDU span 35.010 → 45.019 °C, c̄p = 3968.672 against c_p(40.0145 °C) = 3968.684 J/(kg·K) (3e-6). Water is curved (c_p has a minimum near 35 °C): over 32 → 43.570 °C, c̄p = 4179.160 against c_p(37.785 °C) = 4179.021 (3.3e-5). That is the size of the mismatch the secant removes.

**Tests:** round trip h⁻¹(h(T)) = T; agreement with a fine numerical integral; monotonicity; table-edge errors; per-plate rises sum to the CDU duty to round-off for a 20 K rise at 30–60 °C.

### §5.5 — CDU liquid-to-liquid heat exchanger (counterflow, ε-NTU)

> Drafted with AI assistance at owner request (2026-12-11). Equations and numbers independently cross-checked; owner-approved. Implemented in `eps_counterflow`, `size_cdu`, `cdu_hx`. Every number below was recomputed from the code.

**What it means:** the CDU passes the rack's heat from the TCS (PG25) to the facility water. How much it passes depends on the flows on both sides and on the temperature difference between the hot inlet (rack return) and the cold inlet (facility supply). ε-NTU gives the duty directly from those two inlets, without iterating on outlets.

**Every symbol + unit:** C = ṁ c̄p capacity rate [W/K]; C_min, C_max; C_r = C_min/C_max [–]; UA overall conductance [W/K]; NTU = UA/C_min [–]; ε effectiveness [–]; ṁ_h,ref, ṁ_c,ref design mass flows [kg/s]; n flow exponent [–]; φ_UA fouling factor [–]; f_h, f_c film factors [–]; n_Pr = 1/3 Prandtl exponent [–]; μ [Pa·s], c_p [J/(kg·K)], k [W/(m·K)] at the stream mean, subscript ref at the design-point stream mean.

**Equations (SPEC §5.5):**
$$\varepsilon=\frac{1-e^{-NTU(1-C_r)}}{1-C_r\,e^{-NTU(1-C_r)}}\quad\Big(\varepsilon=\tfrac{NTU}{1+NTU}\ \text{if}\ |1-C_r|<10^{-9}\Big),\qquad \dot Q=\varepsilon\,C_{min}\,(T_{tcs,ret}-T_{fws,sup})$$
$$\frac{1}{UA}=\frac{1}{2\,UA_{ref}}\left[\left(\frac{\dot m_{h,ref}}{\dot m_h}\right)^{n}f_h+\left(\frac{\dot m_{c,ref}}{\dot m_c}\right)^{n}f_c\right]\frac{1}{\phi_{UA}},\qquad n=0.7$$
$$f=\left(\frac{\mu}{\mu_{ref}}\right)^{n-n_{Pr}}\left(\frac{c_p}{c_{p,ref}}\right)^{-n_{Pr}}\left(\frac{k}{k_{ref}}\right)^{n_{Pr}-1},\qquad n_{Pr}=\tfrac13\quad(\text{owner, D21})$$
Outlets: h_tcs,out = h(T_tcs,ret) − Q/ṁ_tcs and h_fws,out = h(T_fws,sup) + Q/ṁ_fws, so both sides balance Q to round-off. The capacity rates use the c̄p of each stream over its span, lagged from the previous loop pass (§6).

**Sizing (`size_cdu`, Appendix A):** 120 kW; TCS 180 L/min of PG25 at 40 °C, ṁ = 3.0297 kg/s, C_tcs = 12,024 W/K; FWS 150 L/min of water at 30 °C, ṁ = 2.4892 kg/s, C_fws = 10,404 W/K; C_r = 0.8653. T_fws,sup = 32 °C, approach 3 K, so T_tcs,sup = 35 °C and T_tcs,ret = 35 + 120,000/12,024 = 44.980 °C. ε = 120,000/(10,404 × 12.980) = 0.8886; inverting the counterflow formula, NTU = ln[(1 − εC_r)/(1 − ε)]/(1 − C_r) = 5.4169; UA_ref = 56,357 W/K (Appendix A 56.4 kW/K); T_fws,ret = 43.534 °C.

**Golden rack (off-design):** ṁ_tcs = 3.0282 kg/s (ρ at 35.04 °C), ṁ_fws = 2.4877 kg/s (ρ at 32 °C): film factors f_tcs 0.99975, f_fws 0.99985 (stream means 40.01 / 37.78 °C), UA = 56,346 W/K, ε = 0.88873, Q = 120,286 W, T_tcs,out = 35.010 °C, T_fws,ret = 43.570 °C.

**Assumptions:**
- Both sides turbulent with n = 0.7 and an equal resistance split at design (SPEC §5.5); wall resistance is not split out.
- **Film properties (owner, decisions.md D21):** from Nu ∝ Re^0.7·Pr^(1/3) and h = Nu·k/D, each side's film resistance scales as μ^(0.7−1/3)·c_p^(−1/3)·k^(−2/3) relative to the properties at the design-point stream means (TCS 39.99 °C, FWS 37.77 °C). f = 1 exactly at the design point, so the sizing and Appendix A are unchanged. At design flows and duty: UA −16.0 % at 25/20 °C stream means (approach 3.33 K) and +12.8 % at 55/50 °C (2.82 K), against 2.94 / 3.05 K without the correction.
- φ_UA ∈ (0, 1] is a uniform derating (fouling or degradation), SPEC §9 range 0.7–1.
- Sizing uses fixed property temperatures (PG25 40 °C, water 30 °C), like Appendix A (D20 item 8).

**Validation:** V3 (C_r → 0 gives 1 − e^(−NTU); the C_r = 1 branch is continuous, rel. < 1e-5 at NTU 0.1, 1, 5.417, 20); Appendix A sizing within 0.1 %. D21: film factor exactly 1 at the reference means (UA = UA_ref bit for bit); design-point approach 3.0 K within 0.1 %.

### §5.6 — Heat rejection: FWS pump heat, dry cooler, bypass and chiller trim

> Drafted with AI assistance at owner request (2026-12-11). Equations and numbers independently cross-checked; owner-approved. Owner decisions 2026-12-10 (D20 items 2, 4). Implemented in `eps_crossflow_unmixed`, `size_drycooler`, `drycooler`, `dispatch_fws`, `chiller`. Every number below was recomputed from the code.

**What it means:** the facility water leaves the CDU warm, picks up the FWS pump's heat, and must come back to the CDU at exactly T_fws_set. The dry cooler rejects heat to outdoor air using fans; it can only cool the water towards the air temperature. When the air is cool, the fans slow down; when it is so cold that even the slowest fan overcools, a bypass sends part of the water around the coil and mixes it back to the setpoint. When the air is too warm, the fans run flat out and a chiller removes the rest. When the air is warmer than the water, the dry cooler is useless and the chiller takes everything.

**Every symbol + unit:** s_fan fan speed fraction [–]; C_air air capacity rate [W/K]; C_w water capacity rate [W/K]; UA_dc [W/K]; W_fan fan power [W]; b share of the FWS flow through the coil [–]; T_dc,in water into the dry cooler [°C]; T_coil coil outlet before mixing [°C]; Q_need load [W]; Q_dc dry-cooler duty [W]; Q_trim chiller duty [W]; COP [–]; η_II second-law efficiency [–]; T_evap, T_cond [K]; ΔT_e, ΔT_c approach temperatures [K].

**FWS pump heat (owner, D20 item 4):** h(T_dc,in) = h(T_fws,ret) + W_pump,fws·η_mot/ṁ_fws. Golden: 721.15 W × 0.80 = 576.9 W, +0.055 K, T_dc,in = 43.625 °C.

**Dry cooler (SPEC §5.6, cross-flow, both fluids unmixed, Incropera):**
$$\varepsilon=1-\exp\!\left[\frac{NTU^{0.22}}{C_r}\left(e^{-C_rNTU^{0.78}}-1\right)\right],\qquad UA=UA_{rated}\,s^{0.6},\quad C_{air}=C_{air,rated}\,s,\quad W_{fan}=W_{fan,rated}\,s^3$$
$$\dot Q_{dc}=\varepsilon\,C_{min}\,(T_{dc,in}-T_{amb})$$
Evaluated with expm1 so C_r → 0 gives exactly 1 − e^(−NTU).

**Sizing (`size_drycooler`, Appendix A):** at s_fan = 1: Q = 120 kW, air 25 °C in with a 10 K rise, so C_air = 12,000 W/K; water 150 L/min at 30 °C properties, C_w = 10,404 W/K (Appendix A prints 10.41 kW/K, a rounding slip; 10,404 is what reproduces its C_r 0.867); water out 32 °C, in 43.534 °C. ε = 120,000/(10,404 × 18.534) = 0.6223, C_r = 0.8670; NTU from a bracketed root on [0, 50] = 1.7818; UA_rated = 18,537 W/K (Appendix A 18.5 kW/K); W_fan,rated = 2.5 % × 120 kW = 3000 W.

**Dispatch (`dispatch_fws`; owner, D20 item 2).** Load Q_need = ṁ_fws·[h(T_dc,in) − h(T_fws,set)]; C_w = ṁ_fws·c̄p(T_set, T_dc,in). Examples at ṁ = 2.488 kg/s, 40 → 30 °C (Q_need = 103,977 W):

| Mode | Condition | Solve | Example |
|---|---|---|---|
| `chiller` | T_amb ≥ T_dc,in, or Q_dc(s = 1) < Q_need and fans off is cheaper: W_chiller(Q_need) < W_fan(1) + W_chiller(Q_trim) (D22) | fans off, W_fan = 0; Q_trim = Q_need | T_amb 40 °C: trim 103,977 W; T_amb 39.5 °C: chiller-only is cheaper (D22) |
| `partial` | Q_dc(s = 1) < Q_need and full fan + trim is no dearer than the chiller alone (D22) | s_fan = 1; T_dc,out ∈ [T_set, T_dc,in] with ṁ[h(T_in) − h(T_out)] = Q_dc(1, c̄p over [T_out, T_in]); Q_trim = ṁ[h(T_out) − h(T_set)] | T_amb 32 °C: T_out 35.019 °C, Q_dc 51,785 W, trim 52,191 W |
| `free` | Q_dc(0.1) < Q_need ≤ Q_dc(1) | s_fan ∈ [0.1, 1] with Q_dc(s) = Q_need | T_amb 15 °C: s_fan 0.4691, W_fan 309.6 W |
| `free` + bypass | Q_dc(0.1) ≥ Q_need | s_fan = 0.1; b ∈ (0, 1] with Q_dc(0.1, b·C_w) = Q_need; T_coil = T_in − Q_need/(b·C_w); mixing returns T_set | 31 → 30 °C, T_amb 5 °C: b = 0.0389, T_coil 5.27 °C, W_fan 3.0 W |

- **Brackets are guaranteed.** Q_dc rises with s (UA and C_air both rise) and with b (more water, more duty). Free: the branch tests give opposite signs at 0.1 and 1. Bypass: −Q_need < 0 at b = 0, ≥ 0 at b = 1. Partial: at T_out = T_set the residual is Q_need − Q_dc(1) > 0 (the branch test, with the same c̄p), at T_out = T_in it is −Q_dc < 0 because T_in > T_amb.
- **Coil freezing (flag, not error).** `coil_freeze_risk` is set when T_coil ≤ 0 °C. Example: 30.5 → 30 °C at −10 °C air: b = 0.0123 and the coil water leaves at the air temperature, −10.0 °C. The secant c̄p over [T_set, T_in] stays inside the table even when T_coil does not. Freezing is not modelled; real units use glycol or drain down (README limitation).
- All energy totals use h; T_coil and b are diagnostics only.
- **Partial or chiller-only (owner, D22).** Both options share T_set and T_amb, hence the COP, so P_cool is continuous at the switch, which sits where W_fan,rated = Q_dc(1)/COP. Golden rack (T_set 32 °C, u = 1): partial → chiller at T_amb 40.689 °C instead of at T_dc,in ≈ 43.63 °C, P_cool 20,315.9 W on both sides (the old step was ≈ 3 kW). s_fan is not optimised in `free` or inside `partial`, because the Carnot-fraction COP is optimistic at low lift. So at very low load, where the partial window vanishes, a downward step remains at the free → chiller edge: −1,339.6 W at u = 0, T_amb 30.96 °C.

**Chiller (SPEC §5.6, Carnot fraction):**
$$COP=\eta_{II}\frac{T_{evap}}{\max(T_{cond}-T_{evap},\,3\,\text{K})},\quad T_{evap}=T_{fws,set}-\Delta T_e,\ T_{cond}=T_{amb}+\Delta T_c\ [\text{K}],\qquad W_{chiller}=\frac{\dot Q_{trim}}{COP}$$
η_II = 0.5, ΔT_e = 5 K, ΔT_c = 10 K. The 3 K minimum lift is clipped and flagged (`lift_clipped`) only when the chiller runs.
- Appendix A: 18 °C / 35 °C: lift 32 K, COP = 0.5 × 286.15/32 = 4.4711; 19 °C: COP 4.6315, so power falls 3.46 % per +1 K setpoint (the industry rule of thumb is 2–3 %/K; V12 discussion).
- Clip example: 30 °C setpoint, 0 °C air: raw lift −15 K, clipped to 3 K, COP 49.69, flagged.

**Golden rack:** the dry cooler is sized for exactly 120 kW, but its load is 120,286 + 577 = 120,863 W, so it runs `partial`: s_fan = 1, W_fan 3000 W, Q_dc = 120,562 W, T_dc,out 32.029 °C, Q_trim = 301.5 W; lift 8 K, COP = 0.5 × 300.15/8 = 18.759, W_chiller = 16.07 W (D20 item 13).

### §5.7 — Totals, pump heat and metrics

> Drafted with AI assistance at owner request (2026-12-11). Equations and numbers independently cross-checked; owner-approved. Owner decision on FWS pump heat 2026-12-10 (D20 item 4).

**Equations (SPEC §5.7):**
$$P_{IT}=N_{tray}\Big(\sum P_{gpu}+\sum P_{cpu}\Big)+Q_{other},\qquad P_{cool}=W_{pump,tcs}+W_{pump,fws}+W_{fan}+W_{chiller}$$
$$P_{total}=P_{IT}+P_{cool},\qquad pPUE_{cool}=\frac{P_{IT}+P_{cool}}{P_{IT}}$$

**Where heat enters (D20 items 4, 7):**
- The GPU and CPU plates add their heat along each branch; the tray return is the enthalpy (mass-weighted) mix of the branches.
- Q_other (8.4 kW, constant, not scaled by u; SPEC §4) is added to the rack return.
- TCS pump heat W_pump,tcs·η_mot enters at the pump, after the CDU: h(T_tcs,sup) = h(T_cdu,out) + W·η_mot/ṁ_tcs. W·η_mot is the shaft power, all of which ends up in the fluid.
- FWS pump heat W_pump,fws·η_mot enters between the CDU outlet and the dry cooler (§5.6).
- All IT heat is liquid-captured (SPEC §5.7).

**Balances (V5, |residual| < 1e-6·Q):**
$$\text{TCS loop: }P_{IT}+W_{pump,tcs}\eta_{mot}=\dot Q_{cdu},\qquad \text{plant: }P_{IT}+W_{pump,tcs}\eta_{mot}+W_{pump,fws}\eta_{mot}=\dot Q_{dc}+\dot Q_{trim}$$

**Golden rack:** P_gpu = 1190 + 210·e^(0.012 × (84.298 − 85)) = 1398.2 W; P_IT = 18 × (4 × 1398.2 + 2 × 300) + 8400 = 119,873 W. TCS pump heat 516.4 × 0.80 = 413.1 W, so 120,286 W reaches the CDU. P_cool = 516.4 + 721.2 + 3000 + 16.1 = 4253.6 W; P_total = 124,127 W; pPUE_cool = 1.0355. The fans are 71 % of P_cool.

### §5.8 — Constraints (feasibility flags)

> Drafted with AI assistance at owner request (2026-12-11). Equations and numbers independently cross-checked; owner-approved. Implemented in `dew_point`, `constraints`. Every flag is true when the constraint is **violated**.

| ID | Violated when | Golden rack |
|---|---|---|
| C1 | T_j_max > T_j_lim − margin (90 °C, margin 0 by design (D20 item 12): feasibility labels use physics truth; the risk margin z·σ̂ lives only in the optimizer (§11.1)) | 84.30 °C, 5.70 K inside |
| C2 | T_tcs_sup < T_dew(24 °C room, RH) + 2 K | 35.04 vs 14.93 °C |
| C3 | T_fws_set > the W-class limit (`w_class` input, default W32) | 32 vs 32 °C: at the limit, not violated (strict >) |
| C4 | T_tcs_ret > 65 °C | 45.02 °C |
| C5 | return-manifold velocity ṁ_tcs/(ρ(T_ret)·πD²/4) > 2.0 m/s, D = 50 mm | 1.531 m/s |
| C6 | any plate not laminar | Re_max 136 |
| C7 | s_tcs ∉ [0.3, 1], s_fws ∉ [0.3, 1], or fans running with s_fan ∉ [0.1, 1] | 0.76, 0.833, 1.0 |

- **Dew point (Magnus, SPEC §5.8):** γ = ln(RH) + aT/(b + T), T_dew = bγ/(a − γ), a = 17.62, b = 243.12 °C. 24 °C, 50 % → 12.933 °C (Appendix A 12.93 °C).
- **C5 uses the return manifold**, the worst case: the same ṁ at the lowest density (D15).
- **C7:** s_tcs outside [0.3, 1] raises in `solve_rack` instead (the hydraulics are not verified there, D15/D20 item 10), so from `solve_rack` C7 can only trip on s_fws. s_fan = 0 (fans off, chiller mode) is not a violation.
- **W-classes:** ASHRAE 5th-edition names carry the maximum facility supply temperature, W17/W27/W32/W40/W45 (checked against secondary sources only, README Sources).
- **Batch rows that fail (D20 items 3, 11):** runaway → C1 = 1; out of property range → C4 = 1; both infeasible, other flags NaN. Not converged → all flags NaN.

### §6 — Loop solver (fixed point)

> Drafted with AI assistance at owner request (2026-12-11). Equations and numbers independently cross-checked; owner-approved. Implemented in `solve_rack` (D20 items 5–8).

**Unknowns (lagged state):** T_tcs,sup, T_tcs,ret, T_cdu,out, T_fws,ret and the outlet of every series plate (n_s GPU, 2 CPU): 7 temperatures for one GPU in series. Every property in a pass is evaluated from the previous pass's state: ρ_sup at T_sup (mass flow), loop-mean props for the lumped components, props_mean per plate, the CDU c̄p of both streams.

**One pass (SPEC §6 steps 2–6):**
1. Pump operating point at s_tcs with the lagged properties → V̇_tcs (at ρ_sup), ṁ_tcs = ρ_sup·V̇_tcs, branch flows x, y (measured at ρ_sup; plate k gets V·ρ_sup/ρ_k).
2. `branch_thermal` along each branch from T_sup (GPU with E1–E9 and leakage, CPU caloric only).
3. Tray mix by enthalpy, + Q_other → T_tcs,ret.
4. CDU at (T_tcs,ret, T_fws,set) → T_cdu,out, T_fws,ret.
5. TCS pump heat → new T_tcs,sup.

**Update and stop:** T_sup ← T_sup + ω(T_sup,new − T_sup) with ω = 0.7; the other temperatures are taken as computed. Converged when every lagged temperature moves less than 1e-6 K in one pass; after 200 passes, `ConvergenceError` with the residual history. The start is T_fws,set + 3 K everywhere. The FWS side is evaluated once after convergence, because the bypass holds T_fws,sup = T_fws,set, so nothing on that side feeds back.

**Behaviour:** golden: first change 11.45 K, then a steady contraction of 0.457 per pass, 16 passes, about 40 ms. Sobol over the §9 ranges: worst 56 passes; about 60 ms per call in Python (SPEC §10 assumed about 10 ms).

**Why 0.457:** one pass maps a change δ in T_sup to a change g·δ in the new T_sup. The CDU passes on 1 − ε·C_min/C_tcs = 1 − 0.8887 × 10,396/12,018 = 0.231 of it; leakage adds Σ dP_gpu/dT_in / C_tcs = 197 W/K / 12,018 W/K = 0.016, so g ≈ 0.235. Relaxed, the contraction is 1 − ω(1 − g) = 1 − 0.7 × 0.765 = 0.465 (measured 0.469 before D21). The CDU film factors (D21) add a small negative path: a warmer return thins both streams and raises UA, so the measured contraction is 0.457. Under-relaxation therefore slows this loop: measured passes at golden are 10 at ω = 1 (contraction 0.207), 13 at 0.85, 16 at 0.7, 20 at 0.5. ω stays at the SPEC §6 value 0.7.

**What the tolerance leaves behind:** the last pass's CDU duty and the heat in differ by about C_tcs × (last T_sup change) ≤ 12,018 W/K × 1e-6 K = 0.012 W: 0.0072 W at golden (6e-8 of Q), inside V5. V9 (100× tighter tolerances) moves every output by < 1e-6 of its scale (P_total for powers, kelvin for temperatures, its own value otherwise; D20 item 15).

**Why T_j_max is not monotone in pump speed (D23).**

> Drafted with AI assistance at owner request (2026-12-11). Equations and numbers independently cross-checked; owner-approved.

With one GPU per branch, T_j = T_tcs,sup + P·(R_fix + R_cal), where R_fix = R_jc + R_TIM + R_base + R_conv and R_cal = 1/(ṁ_gpu·c_p). The loop gives T_tcs,ret − T_tcs,sup = Q_tot/(ṁ_tot·c_p), with Q_tot the tray heat plus Q_other. Subtracting:

T_j − T_tcs,ret ≈ P·R_fix + (P/ṁ_gpu − Q_tot/ṁ_tot)/c_p

Approximate: it takes a single c_p for plate and loop, and the return estimate below ignores TCS pump heat (the subtraction itself is unaffected, because pump heat enters before the supply point).

- **The return is pinned when the CDU is water-side limited** (C_fws < C_tcs): T_tcs,ret − T_fws,set ≈ Q/(ε·C_fws), with ε near 1. TCS flow barely enters, so more flow mostly warms the supply and leaves the return where it was.
- **The bracket rises with flow when a GPU's heat per unit flow is below the loop average** (P/ṁ_gpu < Q_tot/ṁ_tot). The branch share ṁ_gpu/ṁ_tot is nearly constant, so the term is a negative number divided by ṁ_tot, which moves up towards zero. R_fix falls only slowly with flow and cannot always offset it.

**At u = 0.25, T_fws,set = 15 °C, V_fws_frac = 0.4375, R''_TIM = 0.0625, s_tcs 0.5 → 1.0:** the supply rises 2.80 K and T_j − T_sup falls 2.61 K, so T_j rises **0.188 K**. In the form above: T_tcs,ret −0.127 K, and T_j − T_tcs,ret +0.315 K (bracket about +0.53 K, P·R_fix about −0.21 K). P/ṁ_gpu = 18.0 against Q_tot/ṁ_tot = 21.8 kJ/kg at s = 0.5.

| Rerun at the same point | GPU vs loop heat per flow at s = 0.5 [kJ/kg] | ΔT_tcs,ret | ΔT_j (s 0.5 → 1.0) |
|---|---|---|---|
| Reported point | 18.0 < 21.8 | −0.13 K | **+0.188 K** |
| V_fws_frac = 1.0 (water no longer limits) | 18.0 < 21.9 | −1.73 K | −1.469 K |
| Q_other = 0 (hardware sizing unchanged) | 18.0 > 17.4 | −0.09 K | −0.393 K |

Either change removes the reversal: it needs both the pinned return and the unmetered Q_other. SPEC §4 adds Q_other to the return with no flow of its own, so the model probably overstates the effect.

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

### Day 5: full-rack energy balance by hand (golden rack)

> SPEC §16 Day 5 owner check, performed by the owner (2026-12-11); key rows independently re-derived; owner-approved. Like the Day 3 check it uses no project code: the property CSVs (linear interpolation by hand), the config, and the solved state that `scripts/golden_rack.py` prints as givens (T_sup 35.044, T_ret 45.019, T_cdu,out 35.010, T_fws,ret 43.570, T_dc,in 43.626 °C, T_j 84.298 °C, V̇_tcs 179.45 L/min, W_pump,tcs 516.40 W, W_pump,fws 721.15 W). c_p is taken at each stream's mean temperature, as on paper. The table carries full precision; the last bullet gives the 5-significant-figure version. Script: scratchpad `hand_day5.py` (not in the repo).

| Step | By hand | Model |
|---|---|---|
| P_gpu = 1190 + 210·e^(0.012 × (84.298 − 85)) | 1398.2 W | 1398.2 W |
| P_IT = 18 × (4 × 1398.2 + 600) + 8400 | 119,873 W | 119,873 W |
| TCS pump heat 516.40 × 0.80 | 413.1 W | 413.1 W |
| Heat into the TCS | 120,286 W | 120,286 W |
| ṁ_tcs = ρ(35.044) × 179.45/60,000 | 3.0282 kg/s | 3.0282 kg/s |
| ΔT across the CDU = 120,286/(3.0282 × 3968.7) | 10.008 K | 10.009 K |
| UA = 2 × 56,357/[(3.0297/3.0282)^0.7 + (2.4892/2.4877)^0.7] | 56,335 W/K | 56,346 W/K (D21) |
| ε (C_r = 10,396/12,018 = 0.8651, NTU 5.4188) | 0.88871 | 0.88873 (D21) |
| Q_cdu = ε × 10,396 × (45.019 − 32) | 120,283 W | 120,286 W |
| T_fws,ret = 32 + 120,283/10,396 | 43.570 °C | 43.570 °C |
| FWS pump heat 721.15 × 0.80 | 576.9 W | 576.9 W |
| Plant load = 120,286 + 577 | 120,863 W | 120,863 W |
| Q_dc at s_fan = 1 (UA 18,537, C_r 0.8663, ε 0.62263) | 120,564 W | 120,562 W |
| Q_trim = load − Q_dc | 297 W | 301.5 W |
| COP = 0.5 × 300.15/8 | 18.759 | 18.759 |
| W_chiller | 15.8 W | 16.07 W |

- **After D21 (owner, 2026-12-11)** the model's UA includes the film factors f_tcs 0.99975 and f_fws 0.99985 at the golden stream means (40.01 / 37.78 °C). So the Model column reads 56,346 W/K and ε 0.88873 (+0.02 % and +3e-5 against the hand rows, which predate D21). The solved temperatures move by < 1e-4 K, and every other row and both balances are unchanged at the precision shown.
- **Both balances close:** TCS 119,873 + 413 = 120,286 W in, 120,286 W through the CDU; plant 120,286 + 577 = 120,863 W in, 120,562 + 301 = 120,863 W out.
- **Worst deviation 0.002 %** (Q_cdu, −2.6 W; Q_dc +2.1 W). It is the mean-temperature c_p used by hand against the model's enthalpy secant (§5.1 addendum, 3.3e-5 for water over this span), plus 5-digit givens.
- **The trim inherits those few watts** (297 vs 301.5 W, −4.9 W = 0.004 % of the load): it is the difference of two ~120 kW numbers, the same conditioning that V9 measures (D20 item 15). With every intermediate rounded to 5 significant figures, as on paper, the 120 kW quantities carry ±5 W and the trim comes out 290 W; the balances still close to the last digit.
