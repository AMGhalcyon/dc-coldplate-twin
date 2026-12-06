# SPEC — `dc-coldplate-twin`
### Physics-based digital twin + ML surrogate + risk-aware optimizer for direct-to-chip liquid cooling of an AI rack

> **Read this whole file before writing any code.** This is the single source of truth for the project.
> Owner: a mechanical engineer (data analytics second major). Implementer: Claude Code.
> Duration: 4 weeks. Languages: **MATLAB** (physics source of truth) + **Python** (port, data, ML, optimization, app).

---

## Table of contents
0. Environment setup & Day-1 runbook (owner does this before Claude Code starts)
1. One-paragraph pitch
2. What the finished repo must show (headline deliverables)
3. Scope: in / out
4. System definition (what we are modelling)
5. Physics model — equations, by component
6. Solver architecture and numerical rules
7. Reference parameters, design points and the assumption register
8. Validation & cross-check plan (the "airtight" part)
9. Dataset generation
10. ML surrogate
11. Optimization (operational + design)
12. Annual simulation and business metrics
13. Streamlit app
14. Repository structure, tooling, CI
15. Coding rules for Claude Code (also copy into `CLAUDE.md`)
16. 4-week plan with daily milestones and Definition of Done
17. Copy-paste prompts for Claude Code, per milestone
18. Interview-defence checklist (owner must be able to answer these)
19. References
20. Appendix A — golden-case numbers (hand-verified oracle)
21. Appendix B — reference oracle script (for tests only)

---

## 0. Environment setup & Day-1 runbook
> **For Claude Code:** §0.1–0.4 are done by the owner before your first session. Don't install system tools, don't create or change the conda environment, and don't change the Python version. You may *verify* the setup (e.g. `python --version`, the bridge test) and report problems.

### 0.1 Required tools (check each in a terminal)
| Tool | Purpose | Check |
|---|---|---|
| Git (Windows: **Git for Windows**, which also gives Claude Code its Bash shell) | version control | `git --version` |
| GitHub account + GitHub CLI | hosting, CI | `gh --version` |
| VS Code | reading/editing files | open it |
| Miniconda | isolated Python environment | `conda --version` |
| MATLAB **R2023b or newer** | physics source of truth | in MATLAB: `version` |
| Claude Code (paid Claude plan required) | implementer | `claude --version`, `claude doctor` |

### 0.2 Install commands
```bash
# --- Git + GitHub CLI ---
# macOS:   brew install git gh
# Windows: install Git for Windows (git-scm.com), then:  winget install GitHub.cli
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
gh auth login            # GitHub.com -> HTTPS -> login with web browser

# --- Miniconda: install from the official site with defaults ---
# Windows only, once, then reopen PowerShell:
conda init powershell

# --- Claude Code (native installer) ---
# macOS / Linux:       curl -fsSL https://claude.ai/install.sh | bash
# Windows PowerShell:  irm https://claude.ai/install.ps1 | iex
# then open a NEW terminal:
claude --version
claude doctor
```
In MATLAB, run `version` and `matlabroot`; copy the `matlabroot` path for §0.4.

### 0.3 Create the repository
```bash
cd ~/Documents
mkdir dc-coldplate-twin && cd dc-coldplate-twin
git init
# copy this file into the folder and name it exactly SPEC.md
git add SPEC.md
git commit -m "Add project spec"
gh repo create dc-coldplate-twin --public --source=. --remote=origin --push
```
The repo is **public** because the MATLAB CI action runs on GitHub-hosted runners only for public projects, and because recruiters will read it.

### 0.4 Python environment + MATLAB Engine
**Python is pinned to 3.11.** It is supported by the MATLAB Engine for R2023b through R2026a and by every library in §14. Don't use a newer Python: each MATLAB release supports only a fixed set of Python versions.
```bash
conda create -n dcct python=3.11 -y
conda activate dcct
python --version                      # must print 3.11.x

# Install the engine FROM YOUR OWN MATLAB folder (guarantees a version match).
# Do NOT run plain "pip install matlabengine": it targets the newest MATLAB and fails on older releases.
cd "<matlabroot>/extern/engines/python"
python -m pip install .
cd ~/Documents/dc-coldplate-twin

# Bridge test (~20 s): must print 4.0
python -c "import matlab.engine; eng = matlab.engine.start_matlab(); print(eng.sqrt(16.0)); eng.quit()"
```

### 0.5 First Claude Code session (prompt P0)
```bash
conda activate dcct                   # ALWAYS start Claude Code inside the env and project folder
cd ~/Documents/dc-coldplate-twin
claude
```
- Paste **P0** from §17. Optional: press **Shift+Tab** for plan mode to review the plan before files change.
- Read every command before approving it; look twice at anything that deletes files or pushes.
- Read the **ambiguity list** P0 returns and answer it before Day 2.
- Afterwards, install the project and its dev tools: `pip install -e ".[dev]"`.

### 0.6 Verify the scaffold (owner, ~10 min)
1. Folder structure matches §14.
2. `CLAUDE.md` exists and contains all rules from §15.
3. `.gitignore` includes `data/generated/`, `data/weather/`, `__pycache__/`, `.ipynb_checkpoints/`, `*.asv` (MATLAB autosave).
4. `python scripts/make_property_tables.py` → `data/properties/pg25.csv` row **35.0 °C** ≈ ρ 1012.5, c_p 3957, k 0.481, μ 0.001542 (§5.1). If not, the wrong fluid string was used.
5. In MATLAB, from the project folder:
   ```matlab
   cfg = jsondecode(fileread("config/reference_rack.json")); disp(cfg)
   ```
   shows the parameters (e.g. GPU TDP 1400).
6. `pytest` runs (placeholder tests are fine) and `ruff check .` is clean.
7. Commit and push, then check GitHub → **Actions**: the Python job must be green. If the MATLAB job fails on licensing, record it in `docs/decisions.md` and keep that job manual.
   ```bash
   git add -A
   git commit -m "Day 1: scaffold, config, property tables, CI skeleton"
   git push
   ```

### 0.7 Owner task: `docs/physics.md` (written by hand, not by Claude)
Use this template for every equation E1–E10. Day-1 target: **E1–E6**.
```markdown
### E6 — Convective and caloric resistance
**What it means (1–2 plain sentences):** ...
**Equation:** $$R_{conv} = \frac{1}{h A_{eff}}$$
**Every symbol + unit:** h [W/m²·K] = ..., A_eff [m²] = ...
**Assumptions:** fully developed laminar, uniform h, ...
**Sanity check:** what happens as flow → 0? as flow → ∞?
**Where it shows up in results:** ...
```
Then hand-calculate the golden-case geometry (Appendix A): N_ch = 120, D_h = 0.545 mm, v = 0.309 m/s, Re ≈ 126.
Traps: Fanning vs Darcy friction differ by a factor of 4 (E10 uses Fanning → "4×"); L/min → m³/s = divide by 60 000.

### 0.8 Day-1 done checklist
- [ ] `claude --version`, `python --version` (3.11.x) and the MATLAB bridge test all pass
- [ ] Public GitHub repo containing `SPEC.md`, the scaffold and `CLAUDE.md`
- [ ] Property-table spot check at 35 °C passed
- [ ] MATLAB reads the JSON config
- [ ] Python CI job green
- [ ] P0 ambiguity list read and answered
- [ ] `docs/physics.md` E1–E6 written by the owner + golden-case geometry hand-calc matches

### 0.9 Troubleshooting
| Symptom | Fix |
|---|---|
| `conda: command not found` / `conda activate` fails | reopen the terminal; on Windows run `conda init powershell` first |
| Engine error "No compatible MATLAB installation found" / "compatible with version X" | engine/MATLAB mismatch → reinstall from `<matlabroot>/extern/engines/python` (§0.4) |
| `claude` not found after install | open a brand-new terminal; then `claude doctor` |
| Claude Code runs the wrong Python | quit it, `conda activate dcct`, restart `claude` from the project folder |
| CoolProp property values look wrong | check the fluid string is `INCOMP::MPG[0.25]` and temperatures are passed in kelvin |

---

## 1. Pitch
AI racks now dissipate >100 kW and GPUs >1 kW each, so they are cooled by pumping a water–glycol coolant through **cold plates** bolted onto the chips. Facility operators face a three-way trade-off:
**warmer water** → chillers work less (or switch off entirely = "free cooling"), **but** chips run hotter → silicon **leakage power** rises and thermal limits get closer; **more coolant flow** → cooler chips, **but** pump power rises ~cubically with speed.
This project builds a validated physics model of the whole loop (chip → cold plate → rack → CDU → dry cooler/chiller), trains an uncertainty-aware ML surrogate on it, and uses the surrogate to find the **minimum total-power operating point every hour of a year**, verified against the physics model, for multiple climates and ASHRAE liquid-cooling classes.

## 2. Headline deliverables (what the README must show at the top)
1. **Hero figure:** annual total facility power (IT + cooling) for 3 policies × 3 climates, with % savings of the optimized policy.
2. **Validated physics:** table of every validation test (analytic limits, energy balance closure, published-curve comparison, MATLAB↔Python agreement) with pass/fail.
3. **Surrogate quality:** parity plots + error table (MAE, P99 error, max error) on **interpolation** and **extrapolation** test sets, and calibration (coverage) of prediction intervals.
4. **The leakage insight:** plot of total power vs facility-water setpoint showing the interior optimum caused by leakage-vs-chiller trade-off.
5. **Interactive demo:** Streamlit app (sliders → chip temperature, power breakdown, loop schematic with temperatures).
6. **Honest limitations section** + assumption register with sensitivity ranking.

## 3. Scope
**In scope (core):**
- Steady-state model of one rack-level direct-to-chip single-phase loop (TCS), CDU liquid-to-liquid HX, facility water loop (FWS), dry cooler with chiller trim.
- Chip-level resistance network including TIM, spreading, convection, caloric (coolant bulk heating) resistances, and temperature-dependent leakage power (fixed-point coupling).
- Hydraulics: laminar microchannel friction, component losses, pump curve with affinity laws, parallel-branch flow split.
- Dataset generation, global sensitivity analysis, ML surrogate with UQ, risk-aware hourly optimization, annual simulation with real weather, Streamlit app, CI.

**Stretch (only after core Definition of Done is met):**
- S1: Cold-plate geometry Pareto optimization (R_th vs Δp) with NSGA-II.
- S2: Transient lumped model + PID pump control for workload steps.
- S3: Manifold flow maldistribution (U-type vs Z-type) across trays.
- S4: Fouling detection classifier from "sensor" outputs.
- S5: 2-D/3-D conduction FE/FV model of the base plate with hotspot power map.

**Out of scope:** CFD, two-phase cooling, immersion, the air-cooled 10 % of rack heat, real vendor layouts (we use an *illustrative* NVL72-class rack, not a vendor design).

## 4. System definition

```
   GPU die ─R_jc─ lid ─R_TIM─ cold-plate base ─R_spread+1D─ fins/channels ─R_conv─ coolant ─R_cal─ inlet temp
                                                                                     │
 ┌──────────────────────── TCS (Technology Cooling System), PG25 ───────────────────┘
 │ CDU pump (VFD) → rack supply manifold → 18 trays in parallel → each tray: branches of cold plates → return manifold
 │                                                                                    │
 └──────── CDU liquid-to-liquid plate HX (counterflow, ε-NTU) ◄───────────────────────┘
                     │
 ┌──── FWS (Facility Water System), water ────┐
 │ FWS pump → dry cooler (fans, VFD) → chiller trim (only if needed) → back to CDU     │
 └──────────────────────────────────────────────────────────────────────────────────────┘
```

**Reference rack (illustrative, NVL72-class; all values configurable):**
- 18 compute trays × (4 GPUs @ TDP 1400 W + 2 CPUs @ 300 W) = 111.6 kW, plus `Q_other_liquid` = 8.4 kW (switch trays etc., lumped as heat added to the return) → **≈120 kW liquid-captured at full load.**
- Tray topology parameter `gpus_in_series` ∈ {1, 2}: 1 → four GPU plates in parallel; 2 → two parallel branches of two GPU plates in series (downstream GPU sees pre-heated coolant). CPU plates form their own parallel branch. **Branches within a tray share the same Δp; trays are identical, so solve one tray and multiply flow by 18** (maldistribution = stretch S3).
- Coolant: TCS = propylene glycol 25 % by mass (PG25), FWS = water.

**State naming convention (use exactly these names in both languages):**
`T_fws_sup` (FWS supply into CDU), `T_fws_ret`, `T_tcs_sup` (TCS supply to rack), `T_tcs_ret`, `T_j_max` (hottest junction), `s_tcs` (TCS pump speed fraction), `s_fan` (dry-cooler fan speed fraction), `V_tcs_lpm`, `V_fws_lpm`, `u` (GPU utilisation 0–1), `T_amb`, `RH_room`.

## 5. Physics model

> All equations below must appear in `docs/physics.md` with derivation notes **written/checked by the owner**, and each implemented function's docstring must cite the equation number.

### 5.1 Fluid properties
- Use **CoolProp** (`INCOMP::MPG[0.25]` for PG25, `Water` for FWS).
- Generate property tables once in Python (`scripts/make_property_tables.py`) over 0–80 °C in 0.5 °C steps at 200 kPa → `data/properties/{pg25,water}.csv` with columns `T_C, rho, cp, k, mu`.
- **Both MATLAB and Python read the same CSV and use linear interpolation** → guarantees identical properties in both implementations. Out-of-range temperature → raise an error (never extrapolate silently).
- Evaluate properties at the **mean bulk temperature** of each component, iterating (see §6).
- Sanity values (CoolProp 8.1, 35 °C): ρ = 1012.5 kg/m³, c_p = 3957 J/kg·K, k = 0.481 W/m·K, μ = 1.542 mPa·s, Pr = 12.7. Note μ roughly halves between 25 °C and 55 °C — this is why warm water lowers pump Δp in laminar plates.

### 5.2 Cold plate (skived/microchannel, single-phase, laminar)
Geometry: plate width `W`, flow length `L`, channel width `w_c`, fin width `w_f`, channel height `H_c`, base thickness `t_b`, solid conductivity `k_s` (copper 390 W/m·K).

**(E1) Channel count & geometry**
$$N_{ch}=\left\lfloor \frac{W}{w_c+w_f}\right\rfloor,\quad A_{ch}=w_c H_c,\quad D_h=\frac{2w_cH_c}{w_c+H_c},\quad \alpha=\frac{\min(w_c,H_c)}{\max(w_c,H_c)}$$

**(E2) Velocity, Reynolds, Prandtl, Graetz**
$$v=\frac{\dot V_{plate}}{N_{ch}A_{ch}},\quad Re=\frac{\rho v D_h}{\mu},\quad Pr=\frac{c_p\mu}{k},\quad Gz=\frac{D_h}{L}\,Re\,Pr$$

**(E3) Fully-developed laminar friction & Nusselt (Shah & London, rectangular duct)** — *Fanning* friction factor:
$$f_F Re = 24\left(1-1.3553\alpha+1.9467\alpha^2-1.7012\alpha^3+0.9564\alpha^4-0.2537\alpha^5\right)$$
$$Nu_{fd}=8.235\left(1-2.0421\alpha+3.0853\alpha^2-2.4765\alpha^3+1.0578\alpha^4-0.1861\alpha^5\right)$$
Limit checks (unit tests): α→0 gives 24 and 8.235 (parallel plates); α=1 gives 14.23 and 3.61 (square duct).

**(E4) Thermally-developing correction (Hausen form, documented approximation)**
$$Nu=Nu_{fd}+\frac{0.0668\,Gz}{1+0.04\,Gz^{2/3}},\qquad h=\frac{Nu\,k}{D_h}$$
Document that Hausen was derived for circular tubes (constant wall temperature); upgrade option: Lee & Garimella (2006) rectangular-microchannel correlation. Make the correlation selectable via config (`nu_model: "hausen" | "fully_developed"`).

**Regime guard:** Re < 2000 → laminar equations above. Re > 3000 → Gnielinski with Petukhov friction. 2000–3000 → linear blend **and** set a `regime_flag="transitional"` output. Never silently extrapolate.

**(E5) Fin efficiency & effective area** (fins between channels, adiabatic tip at the lid):
$$m=\sqrt{\frac{2h}{k_s w_f}},\quad \eta_f=\frac{\tanh(mH_c)}{mH_c},\quad A_{eff}=N_{ch}L\,(w_c+2\eta_f H_c)$$

**(E6) Convective and caloric resistances**
$$R_{conv}=\frac{1}{hA_{eff}},\qquad R_{cal}=\frac{1}{\dot m c_p}$$
$R_{cal}$ referenced to the **inlet** = coolant temperature rise per watt. Note: in fully-developed laminar flow, h is (almost) independent of flow rate, so **the flow-dependence of plate resistance comes mostly from R_cal** — this is a key insight to show in a plot.

**(E7) Base conduction + spreading resistance (Lee, Song, Au & Moran 1995)**, square areas mapped to equivalent circles:
$$r_1=\sqrt{A_{src}/\pi},\; r_2=\sqrt{A_p/\pi},\; \varepsilon=\frac{r_1}{r_2},\; \tau=\frac{t_b}{r_2},\; Bi=\frac{h_{eff}r_2}{k_s},\; h_{eff}=\frac{1}{R_{conv}A_p}$$
$$\lambda=\pi+\frac{1}{\varepsilon\sqrt\pi},\qquad \Phi=\frac{\tanh(\lambda\tau)+\lambda/Bi}{1+(\lambda/Bi)\tanh(\lambda\tau)}$$
$$\psi_{max}=\frac{\varepsilon\tau+(1-\varepsilon)\Phi}{\sqrt\pi},\qquad R_{base}=\frac{\psi_{max}}{\sqrt\pi\,k_s\,r_1}$$
(`R_base` = 1-D conduction **plus** maximum spreading.) Limit tests: ε→1 ⇒ R_base → t_b/(k_s A_p); ε→0, τ→∞, Bi→∞ ⇒ R_base → 1/(π k_s r_1) (isoflux disc on half-space, centroid temperature).

**(E8) TIM and junction-to-case**
$$R_{TIM}=\frac{R''_{TIM}}{A_{src}},\qquad R_{jc}\ \text{(lumped parameter, assumed)}$$

**(E9) Junction temperature of one plate (conservative hot-spot estimate)**
$$T_j=T_{in}+Q_{chip}\left(R_{jc}+R_{TIM}+R_{base}+R_{conv}+R_{cal}\right)$$
Conservative because the spreading peak (centre) and the hottest coolant (outlet) are added as if co-located. State this in docs.
For series plates: $T_{in,k+1}=T_{in,k}+Q_k/(\dot m c_p)$.

**(E10) Plate pressure drop** (Darcy form, with Fanning f → multiply by 4):
$$\Delta p_{plate}=4f_F\frac{L}{D_h}\frac{\rho v^2}{2}+K_{plate}\frac{\rho v_{port}^2}{2}$$
`K_plate` lumps inlet/outlet plenums and ports (config; default 3.0, port ID 6 mm). Laminar ⇒ channel Δp ∝ μ·V (linear), ports ∝ V².

### 5.3 Chip power and leakage coupling (fixed point)
GPU power = dynamic + temperature-dependent leakage (exponential empirical model; cf. Zapater et al.):
$$P_{leak}(T_j)=f_{leak}\,TDP\,e^{\beta(T_j-T_{ref})},\qquad P_{dyn}=u\,(1-f_{leak})\,TDP$$
$$P_{gpu}=P_{dyn}+P_{leak}(T_j),\qquad T_j=T_{in}+P_{gpu}R_{tot}$$
Defaults (ASSUMED, sensitivity-tested): f_leak = 0.15 at T_ref = 85 °C, β = 0.012 K⁻¹. So at u = 1, T_j = 85 °C, P = TDP exactly.
Solve by fixed-point iteration; contraction factor $\kappa=\beta P_{leak}R_{tot}$ must be < 1 (assert and log it; typical ≈0.1). Tolerance 1e-6 K, max 50 iterations, else raise.
CPUs: constant power × u (no leakage model; keep simple).

### 5.4 Rack hydraulics and pump
Components on the TCS loop (each `Δp = Δp_ref·(V/V_ref)^n·(μ/μ_ref)^m` unless computed physically):

| Component | Model | Default reference (ASSUMED) |
|---|---|---|
| Cold plates | E10 (physical) | — |
| Tray QDs + tray piping (per tray) | quadratic, n=2 | 25 kPa @ 10 L/min per tray |
| Rack manifolds | quadratic | 15 kPa @ 240 L/min |
| CDU HX (TCS side) | n=1.8 | 40 kPa @ 180 L/min |
| Filter/strainer | quadratic | 10 kPa @ 180 L/min |

**Flow split inside a tray:** solve for branch flows such that all branches have equal Δp and sum to the tray flow (1-D root find on Δp; use bracketing `brentq`/`fzero`).
**Pump curve with affinity laws** (closed loop ⇒ no static head):
$$\Delta p_{pump}(\dot V,s)=a_0 s^2 - a_2 \dot V^2$$
Size it from design points (do not hard-code a₀,a₂): at s = 1 the operating point must deliver **2.0 L/min per kW of design heat (240 L/min)** against the system curve, with shut-off pressure = 1.3 × design Δp. Compute a₀, a₂ in `size_pump()` and log them.
Efficiency: $\eta_{pump}(\dot V/s)=\eta_{max}\left[1-\left(\frac{\dot V/s-\dot V_{BEP}}{\dot V_{BEP}}\right)^2\right]$, clipped ≥ 0.2, η_max = 0.65; motor+VFD efficiency 0.90.
$$W_{pump}=\frac{\dot V\,\Delta p}{\eta_{pump}\,\eta_{mot}}$$
Operating point: solve $\Delta p_{pump}(\dot V,s)=\Delta p_{sys}(\dot V)$ for $\dot V$ (bracketed root).
Same structure for the FWS pump, but FWS system curve = single quadratic, 150 kPa @ design flow (ASSUMED).

### 5.5 CDU liquid-to-liquid HX (counterflow, ε-NTU)
$$C_{min}=\min(C_h,C_c),\ C_r=\frac{C_{min}}{C_{max}},\ NTU=\frac{UA}{C_{min}},\quad \varepsilon=\frac{1-e^{-NTU(1-C_r)}}{1-C_r e^{-NTU(1-C_r)}}\ \ (\text{if } |1-C_r|<10^{-9}:\ \varepsilon=\tfrac{NTU}{1+NTU})$$
$$\dot Q=\varepsilon C_{min}\,(T_{tcs,ret}-T_{fws,sup})$$
UA scales with flows (plate HX, both sides turbulent, exponent n = 0.7, equal resistance split at design):
$$\frac{1}{UA}=\frac{1}{2UA_{ref}}\left[\left(\frac{\dot m_{h,ref}}{\dot m_h}\right)^{n}+\left(\frac{\dot m_{c,ref}}{\dot m_c}\right)^{n}\right]\cdot\frac{1}{\phi_{UA}}$$
`phi_UA` ∈ (0,1] = fouling/degradation factor (1 = clean).
**Size UA_ref from a design point** (`size_cdu()`): 120 kW, TCS 180 L/min, FWS 150 L/min, approach (T_tcs_sup − T_fws_sup) = 3.0 K → expected UA_ref ≈ 56.4 kW/K (see Appendix A).

### 5.6 Heat rejection: dry cooler + chiller trim (FWS side)
Water leaving the CDU (T_fws_ret) goes to the dry cooler, then the chiller trims to setpoint `T_fws_set` if the dry cooler alone cannot reach it.

**Dry cooler** (cross-flow, both fluids unmixed, ε-NTU approximation, Incropera):
$$\varepsilon=1-\exp\!\left[\frac{NTU^{0.22}}{C_r}\left(e^{-C_r NTU^{0.78}}-1\right)\right]$$
Air flow ∝ s_fan; $UA_{dc}=UA_{dc,rated}\,s_{fan}^{0.6}$ (air-side dominated, ASSUMED exponent); $W_{fan}=W_{fan,rated}\,s_{fan}^3$.
Size from design point (`size_drycooler()`): at s_fan = 1, T_amb = 25 °C, 120 kW, FWS 150 L/min, outlet water = 32 °C; air temperature rise 10 K at rated; W_fan,rated = 2.5 % of rated heat (ASSUMED).
**Dispatch rule:** find the minimum s_fan ∈ [0.1, 1] so that dry-cooler outlet ≤ T_fws_set (bracketed root; monotone). If even s_fan = 1 is insufficient → s_fan = 1 and chiller removes the remainder.

**Chiller** (Carnot-fraction model):
$$COP=\eta_{II}\frac{T_{evap}}{T_{cond}-T_{evap}},\quad T_{evap}=T_{fws,set}-\Delta T_e,\ T_{cond}=T_{amb}+\Delta T_c\ \ [\text{K}]$$
$$W_{chiller}=\frac{\dot Q_{trim}}{COP},\qquad \dot Q_{trim}=\dot m_{fws}c_p\,(T_{dc,out}-T_{fws,set})$$
Defaults (ASSUMED): η_II = 0.5, ΔT_e = 5 K, ΔT_c = 10 K. Guard: if T_cond − T_evap < 3 K, clip to 3 K (avoid division blow-up) and flag. Cross-check: model gives ≈3.5 % chiller power reduction per +1 K setpoint at 18 °C/35 °C — compare with the industry rule of thumb of ~2–3 %/K and discuss.

### 5.7 Totals and metrics
$$P_{IT}=\sum P_{gpu}+\sum P_{cpu}+Q_{other},\quad P_{cool}=W_{pump,tcs}+W_{pump,fws}+W_{fan}+W_{chiller}$$
$$P_{total}=P_{IT}+P_{cool},\qquad pPUE_{cool}=\frac{P_{IT}+P_{cool}}{P_{IT}}$$
Liquid heat to CDU = P_IT (all IT heat assumed liquid-captured in this model) + pump heat added to fluid (include W_pump,tcs·η_mot as heat into TCS — small, but include it so energy balances close exactly).

### 5.8 Constraints (used in feasibility flags and optimization)
| ID | Constraint | Default |
|---|---|---|
| C1 | T_j_max ≤ T_j_lim − margin | T_j_lim = 90 °C (ASSUMED design limit), margin from UQ (§11) |
| C2 | T_tcs_sup ≥ T_dew(room) + 2 K | room 24 °C, RH from input; Magnus formula (a=17.62, b=243.12 °C) |
| C3 | T_fws_set ≤ W-class limit | selectable W17/W27/W32/W40/W45 (ASHRAE 5th ed. naming) |
| C4 | T_tcs_ret ≤ 65 °C | material limit (ASSUMED) |
| C5 | pipe velocity in rack manifold ≤ 2.0 m/s | manifold ID 50 mm (ASSUMED) |
| C6 | Re regime laminar in plates (or flagged) | — |
| C7 | s_tcs ∈ [0.3, 1], s_fan ∈ [0.1, 1] | — |

## 6. Solver architecture and numerical rules
`solve_rack(inputs, cfg) -> outputs` (steady state). Algorithm:
1. Guess T_tcs_sup = T_fws_set + 3 K.
2. Hydraulics: pump operating point (s_tcs) → V_tcs; split flow tray→branches (properties at current mean temps).
3. Thermal per branch, plate by plate in series order, with leakage fixed point for each GPU (§5.3).
4. Sum heat (incl. pump heat) → T_tcs_ret = T_tcs_sup + Q/(ṁc_p).
5. FWS side: dry cooler dispatch + chiller trim gives the FWS supply temperature delivered to the CDU (= T_fws_set if achievable, else not applicable since chiller trims exactly).
6. CDU ε-NTU → new T_tcs_sup. Under-relax (ω = 0.7) and repeat 2–6 until |ΔT| < 1e-6 K on all loop temperatures (max 200 iterations; else raise `ConvergenceError` with the residual history).
7. Return outputs **plus diagnostics**: iterations, final residuals, energy-balance residuals per component, regime flags, constraint flags, contraction factor κ.

Rules:
- Every root-find is **bracketed** (Brent/fzero with bracket). No unbracketed Newton.
- All internal quantities SI (K or °C clearly suffixed, m³/s, Pa, W). L/min only at the I/O boundary, with explicit converters `lpm_to_m3s()`.
- No magic numbers in code: everything comes from `config/reference_rack.json` (MATLAB: `jsondecode`, Python: `json`).
- Vectorized batch API: `solve_rack_batch(table)` for dataset generation.

## 7. Reference parameters & assumption register
`config/reference_rack.json` holds all of the following. `docs/assumptions.md` lists each with: value, unit, status (**VERIFIED** source / **LITERATURE** range / **ASSUMED**), source, plausible range, Sobol total-order index for T_j_max and P_total (filled in Week 2).

| Parameter | Default | Status / note |
|---|---|---|
| GPU TDP | 1400 W | LITERATURE: Blackwell-Ultra-class parts reported ~1.4 kW |
| CPU power | 300 W | ASSUMED |
| Trays / GPUs per tray | 18 / 4 | illustrative NVL72-class |
| Q_other_liquid | 8.4 kW | ASSUMED (to reach ~120 kW) |
| Design flow ratio | 1.5 L/min/kW (normal), 2.0 at s=1 | LITERATURE: OCP OAI guideline 1.25–2.0 L/min/kW |
| Plate W × L | 60 × 60 mm | ASSUMED |
| w_c / w_f / H_c / t_b | 0.30 / 0.20 / 3.0 / 2.0 mm | ASSUMED (skived-fin typical) |
| A_src (lid footprint) | 40 × 40 mm | ASSUMED |
| k_s | 390 W/m·K | VERIFIED (copper) |
| R_jc | 0.010 K/W | ASSUMED |
| R''_TIM | 0.03 K·cm²/W (range 0.01–0.10) | LITERATURE range (liquid metal → paste) |
| f_leak, β, T_ref | 0.15, 0.012 K⁻¹, 85 °C | ASSUMED (sensitivity-tested) |
| T_j_lim | 90 °C | ASSUMED design limit |
| CDU approach @design | 3.0 K | ASSUMED (typical 2–5 K) |
| Chiller η_II, ΔT_e, ΔT_c | 0.5, 5 K, 10 K | ASSUMED |
| Dry cooler fan power | 2.5 % of rated heat | ASSUMED |
| Electricity price | 0.08 $/kWh | ASSUMED, user-editable |
| Room | 24 °C, RH 20–70 % | ASSUMED |

**Rule:** if any test fails because of a parameter, Claude Code must **not** tune parameters to make it pass without logging the change in `docs/assumptions.md` with justification and the owner's approval.

## 8. Validation & cross-check plan ("airtight")
Each item becomes an automated test (pytest and/or `matlab.unittest`) unless marked *(report)*.

| ID | Check | Pass criterion |
|---|---|---|
| V1 | Shah–London limits (α→0, α=1) | within 0.1 % of 24 / 8.235 and 14.23 / 3.61 |
| V2 | Spreading limits (ε→1; half-space) | rel. err < 1e-3 |
| V3 | ε-NTU: C_r→0 gives 1−e^{−NTU}; C_r=1 branch continuous with C_r=0.999999 | rel. err < 1e-5 |
| V4 | **Golden case** (Appendix A) reproduced | every listed quantity within 0.1 % |
| V5 | **Energy balance** per component and whole loop at 1000 random feasible points | |residual| < 1e-6 × Q |
| V6 | **MATLAB ↔ Python** on 1000 random inputs | max rel. diff < 1e-8 on all outputs |
| V7 | Monotonicity (physics): T_j_max ↑ with u, T_fws_set, R''_TIM; ↓ with s_tcs | property-based tests (`hypothesis`) |
| V8 | Affinity laws: pump power ∝ s³ for pure-quadratic system (set plates to quadratic mode) | within 0.5 % |
| V9 | **Solver tolerance study** (the lumped model has no mesh, so this replaces a grid-independence study): outputs change < 1e-6 relative when all tolerances are tightened 100× | pass |
| V10 *(report)* | Published plate curve shape: compute R_plate vs flow 0.3–3 L/min; compare **slope** with a published GPU cold-plate curve (≈0.017 °C/W @1.5 L/min → ≈0.012 @3 L/min). Report with **both** inlet-referenced and mean-fluid-referenced definitions (R_cal vs R_cal/2) — the reference-temperature definition differs between sources; discuss. | qualitative; document |
| V11 *(report)* | Order-of-magnitude: total plate resistance vs ~0.02 °C/W reported for advanced cold plates (Uptime Institute) | within factor 1.5; discuss gap |
| V12 *(report)* | Chiller sensitivity %/K vs 2–3 %/K rule of thumb | discuss |
| V13 | Leakage fixed point: κ < 1 everywhere in dataset; iterations ≤ 20 | assert |
| V14 *(stretch S5)* | FE/FV base-plate conduction vs E7 for uniform source | within 10 % |

## 9. Dataset generation
**Sampler:** scrambled Sobol (`scipy.stats.qmc.Sobol`, seed fixed) — better space-filling than random; N = 2¹⁵ = 32 768 for the operating dataset.

| Input | Range | Note |
|---|---|---|
| u | 0.10 – 1.00 | GPU utilisation |
| T_amb | −10 – 45 °C | outdoor dry bulb |
| RH_room | 0.20 – 0.70 | for dew point |
| T_fws_set | 15 – 45 °C | decision variable |
| s_tcs | 0.30 – 1.00 | decision variable |
| V_fws_frac | 0.40 – 1.20 | decision variable (× design 150 L/min) |
| R''_TIM | 0.01 – 0.10 K·cm²/W | uncertain parameter (robustness) |
| phi_UA | 0.70 – 1.00 | CDU fouling |
| gpus_in_series | {1, 2} | categorical, 50/50 |

**Outputs (columns):** `T_j_max, T_tcs_sup, T_tcs_ret, T_fws_ret, V_tcs_lpm, dp_tcs_kPa, W_pump_tcs, W_pump_fws, s_fan, W_fan, W_chiller, mode (free|partial|chiller), P_IT, P_cool, P_total, pPUE_cool, Re_max, flags C1–C7, converged, iterations`.
- Store as Parquet `data/generated/operating_v{N}.parquet` + sidecar JSON metadata: config hash (SHA-256 of JSON), git commit, seed, code version, timestamp, CoolProp version.
- Keep **non-converged** and **infeasible** rows (flagged) — the surrogate must learn feasibility.
- Generation path: Python calls MATLAB through the **MATLAB Engine API** (`matlabengine` package) in batches of 1024; fallback: Python port (identical by V6). Log time per evaluation — needed for the "why a surrogate" argument.

**Global sensitivity (Week 2):** Sobol indices with SALib (Saltelli sampling, N_base = 1024) over the uncertain parameters (R_jc, R''_TIM, f_leak, β, η_II, CDU approach, pump η_max, fan power fraction) at 3 representative operating points. Output: bar chart of total-order indices → fills the assumption register.

## 10. ML surrogate
**Why a surrogate if the physics model is fast?** Measure it. The annual optimization needs ≈ 8760 h × 3 climates × 3 W-classes × ~200 optimizer evaluations ≈ 1.6 × 10⁷ model calls; at ~10 ms per physics call that is ~44 h, versus seconds for a batched surrogate. Also: the surrogate is differentiable and returns uncertainty. **Report the measured timings honestly; if the physics model turns out fast enough, say so.**

**Targets:** `T_j_max`, `P_IT`, `W_pump_tcs`, `W_pump_fws`, `W_fan`, `W_chiller`, `T_tcs_sup`, `T_tcs_ret`, plus classifier for `mode` and feasibility.
- `W_chiller` is **zero-inflated** (free cooling) → **hurdle model**: classifier P(chiller on) × regressor on positive rows (log-transform).
- Engineered physics features (keep raw too): ṁc_p of TCS, Q_design·u/(ṁc_p) (caloric rise estimate), T_fws_set − T_amb, Re estimate, dew-point margin.

**Splits (all reported):**
1. Random 70/15/15 (interpolation).
2. **Extrapolation:** train T_amb < 35 °C → test T_amb ≥ 35 °C; and train u ≤ 0.9 → test u > 0.9.
3. Topology hold-out: train gpus_in_series=1 only → test =2 *(expect failure; report as a limitation demo)*.

**Models (in this order):**
1. Baselines: ridge on 2nd-order polynomial features; physics-only "0-D estimate" (`T_in + Q·R_design`).
2. Gradient boosting (XGBoost/LightGBM) with **monotone constraints** for T_j_max: +u, +T_fws_set, +R''_TIM, −s_tcs, −V_fws_frac.
3. Multi-output MLP (PyTorch): standardized inputs, 3–4 hidden layers × 128, SiLU, AdamW, early stopping on val loss.
4. **Residual (hybrid) model:** ML predicts (physics 0-D estimate − truth) correction. Compare with 2 and 3.
5. **UQ:** deep ensemble of 5 MLPs (mean ± std) and quantile GBM (5 %/95 %). Compare.

**Metrics & acceptance targets (adjust only with justification):**
| Target | Metric | Interp. test target |
|---|---|---|
| T_j_max | MAE / P99 |err| / max |err| | ≤ 0.3 K / ≤ 1.0 K / report |
| P_total | MAPE | ≤ 1 % |
| W_chiller | MAPE on positive rows; hurdle classifier accuracy | ≤ 5 %; ≥ 99 % |
| Feasibility (C1) | **false-safe rate** (predicted feasible, actually infeasible) | ≤ 0.5 % |
| 90 % prediction interval | empirical coverage | 87–93 % (interp.), report extrap. |

Also required: parity plots, residual vs each input, **error vs distance-to-training-data** (uncertainty should grow in extrapolation), SHAP summary for T_j_max and P_total, a `MODEL_CARD.md` (intended use, ranges, known failure modes).

**Physics-consistency checks on the surrogate (tests):** monotonicity on 10 000 random 1-D sweeps (violation rate reported; must be 0 for the monotone GBM); predicted T_tcs_ret − T_tcs_sup vs P_IT/(ṁc_p) residual distribution.

## 11. Optimization
### 11.1 Operational (hourly) problem — core
Given (u, T_amb, RH_room, W-class) choose x = (T_fws_set, s_tcs, V_fws_frac):
$$\min_x\ P_{total}(x)\quad \text{s.t.}\quad \hat T_{j,max}(x)+z\,\hat\sigma_{T_j}(x)\le T_{j,lim},\ \text{C2–C7}$$
- z = 1.645 (one-sided 95 %) — **risk-aware** constraint using surrogate uncertainty.
- Solver: Optuna (TPE, 150 trials, constraints via `constraints_func`) **and** scipy SLSQP from 5 starts using MLP gradients; keep the better.
- **Mandatory verification:** re-evaluate the chosen x with the physics model; if C1 is violated, tighten margin (z += 0.5) and re-solve; log every such event.
- **Ground truth check (V-OPT):** for 20 representative conditions, brute-force grid on the physics model (30 × 20 × 10 = 6000 evals each). Pass: surrogate-optimum objective within 1 % of grid optimum and zero constraint violations.

### 11.2 Design problem — stretch S1
Decision: w_c, w_f, H_c (manufacturing bounds: w_c ≥ 0.10 mm, w_f ≥ 0.10 mm, H_c/w_c ≤ 15). Objectives: min R_plate at 2 L/min, min Δp_plate. NSGA-II (`pymoo`), physics model directly (cheap). Plot Pareto front; mark the reference geometry.

## 12. Annual simulation
- Weather: hourly T and RH for one recent full year from the **Open-Meteo historical archive API** (free, no key) — or `meteostat`. Cache CSV in `data/weather/` (gitignored, with download script). Climates: **Phoenix AZ** (hot/dry), **Ashburn VA** (data-centre hub, humid), **Dublin IE** (cool).
- Workload: two profiles — `training` (u ~ N(0.9, 0.05) clipped) and `inference` (diurnal sinusoid 0.4–0.95 + noise), seed fixed.
- Policies:
  - **A – Legacy:** T_fws_set = 18 °C, s_tcs giving 1.5 L/min/kW, V_fws_frac = 1.
  - **B – Warm-water fixed:** T_fws_set = W-class limit − 2 K, same flows.
  - **C – Optimized hourly** (§11.1).
- Outputs per climate × policy × W-class (W32, W40): annual MWh (IT, cooling, total), cost $, free-cooling hours, max T_j, hours with any constraint violation (**must be 0**), mean pPUE_cool.
- **Physics audit:** re-run 5 % of policy-C hours (random, stratified by month) with the physics model; report the absolute difference distribution.
- Present savings as **"model-estimated, under stated assumptions"** — never as guaranteed real-world savings.

## 13. Streamlit app (`app/streamlit_app.py`)
- Sidebar: u, T_amb, RH, W-class, topology, and manual x or "optimize" button.
- Panels: (1) loop schematic (SVG/plotly) with live temperatures; (2) power breakdown stacked bar; (3) T_j with uncertainty band and limit line; (4) total power vs T_fws_set curve (the leakage-optimum plot) at current conditions; (5) annual results tab (pre-computed).
- Uses the Python port + saved surrogate only (no MATLAB at runtime) so it deploys on Streamlit Community Cloud.

## 14. Repository structure, tooling, CI
```
dc-coldplate-twin/
├── README.md               # hero figure, 3 key numbers, how to run, validation table, limitations
├── CLAUDE.md               # §15 rules
├── MODEL_CARD.md
├── LICENSE                 # MIT
├── pyproject.toml          # deps, ruff, pytest config
├── environment.yml
├── config/
│   ├── reference_rack.json
│   └── sampling_bounds.json
├── data/
│   ├── properties/         # pg25.csv, water.csv (committed, small)
│   ├── weather/            # gitignored, created by script
│   └── generated/          # gitignored parquet + metadata
├── docs/
│   ├── physics.md          # derivations E1–E10 (owner-written)
│   ├── validation.md       # V1–V14 results
│   ├── assumptions.md      # register + Sobol ranking
│   └── decisions.md        # short ADR-style log of design choices
├── matlab/
│   ├── +dcct/              # package: props, coldplate, spreading, leakage, branch_network,
│   │                       # pump, cdu_hx, drycooler, chiller, constraints, solve_rack, solve_rack_batch,
│   │                       # size_pump, size_cdu, size_drycooler, load_config
│   ├── scripts/            # run_golden_case.m, sweep_plate_flow.m
│   └── tests/              # matlab.unittest classes mirroring V-tests
├── src/dcct/
│   ├── physics/            # Python port, same function names
│   ├── bridge/matlab_engine.py
│   ├── data/               # sampling.py, generate.py, io.py
│   ├── sensitivity/sobol.py
│   ├── surrogate/          # features.py, models.py, train.py, evaluate.py, uq.py, hurdle.py
│   ├── optimize/           # operational.py, verify.py, design_pareto.py
│   ├── annual/             # weather.py, workload.py, simulate.py, report.py
│   └── viz/                # consistent plotting style
├── scripts/                # make_property_tables.py, download_weather.py, CLI entry points
├── app/streamlit_app.py
├── notebooks/              # 01_physics_sanity, 02_eda, 03_sensitivity, 04_surrogate, 05_optimization, 06_annual
├── tests/                  # pytest: test_props, test_coldplate, test_spreading, test_hx, test_leakage,
│                           # test_energy_balance, test_golden, test_cross_impl, test_surrogate_physics
├── reports/figures/
└── .github/workflows/ci.yml
```
**Tooling:** Python **3.11 (pinned; conda env `dcct`, see §0.4)** — set `requires-python = ">=3.11,<3.12"` in `pyproject.toml`; numpy, scipy, pandas, pyarrow, CoolProp, scikit-learn, xgboost (or lightgbm), torch, optuna, SALib, shap, pymoo (stretch), matplotlib, plotly, streamlit, pytest, hypothesis, ruff. MATLAB R2023b+ (base MATLAB only for core; PDE Toolbox optional for S5).
**CI:** job 1 = ruff + pytest (Python port, golden, energy balance, surrogate physics tests on a tiny model). Job 2 = MATLAB tests via `matlab-actions/setup-matlab` + `run-tests` (works on GitHub-hosted runners for public repos; if licensing fails, keep job 2 manual and note it). Job 3 (manual dispatch) = V6 cross-implementation check.
**Reproducibility:** global seeds; `make all` (or `python -m dcct.cli all`) regenerates every figure from scratch; figures saved with script name in filename.

## 15. Rules for Claude Code (copy into `CLAUDE.md`)
1. **Physics first.** Implement and pass V1–V5 before any ML code. Do not start Week 3 work until the owner signs off Week 1–2 checklists.
2. **No silent assumptions.** Every new constant goes in `config/*.json` and `docs/assumptions.md` with status and source.
3. **Never tune parameters or loosen tolerances to make a test pass.** If a test fails, stop and report: expected, got, suspected cause.
4. **Docstrings cite equations** (E1…E10) and units for every argument and return.
5. **SI internally; suffix units in names** (`_C`, `_K`, `_Pa`, `_W`, `_m3s`, `_lpm`). Fanning vs Darcy friction must be explicit in variable names (`f_fanning`).
6. **Bracketed root finding only**; raise informative errors on non-convergence; return diagnostics.
7. **Same function names and signatures** in MATLAB and Python; the Python port must match MATLAB to 1e-8 (V6).
8. **Data-leakage discipline in ML:** fit scalers/encoders on train only; never use test sets for model selection; report all three split types.
9. **Optimizer outputs are never trusted without physics re-verification** (§11.1).
10. Small commits with clear messages; one feature per PR/branch; update `docs/decisions.md` for any design choice.
11. At the end of each milestone: run full test suite, regenerate figures, print a short summary of what changed and what the owner must review.
12. Ask the owner before: changing an equation, adding a dependency, changing scope.
13. **Environment:** run everything in the `dcct` conda env (Python 3.11). Install packages only through `pyproject.toml` + `pip install -e ".[dev]"`; never install globally, never change the Python version, never reinstall the MATLAB Engine (§0.4 is owner-only).

## 16. 4-week plan (Definition of Done per week)

### Week 1 — Physics core (MATLAB) + Python port
| Day | Work | Owner task (do yourself) |
|---|---|---|
| 1 | Environment setup + P0: repo scaffold, CLAUDE.md, config JSON, property tables, CI skeleton (follow §0) | Write `docs/physics.md` E1–E6 by hand (§0.7 template); E7–E10 on Day 2 |
| 2 | `coldplate` (E1–E6, E10) + V1 tests | Hand-calc golden case on paper; compare |
| 3 | `spreading`, TIM, `leakage` fixed point + V2, V13, V4 (plate part) | Explain why R_cal dominates flow sensitivity |
| 4 | `branch_network`, `pump`, `size_pump`, series plates | Sketch system curve vs pump curve by hand |
| 5 | `cdu_hx`, `drycooler`, `chiller`, `solve_rack` + V3, V5, V9 | Check one full-rack energy balance by hand |
| 6 | Python port of all modules + V6, V7, V8 | Review property-based test failures |
| 7 | Buffer; V10–V12 report plots; README v0 | Write the validation narrative |
**DoD W1:** V1–V9, V13 green in both languages; golden case reproduced; plate-flow plot and loop-energy-balance plot in `reports/figures/`.

### Week 2 — Data, sensitivity, baseline annual
| Day | Work |
|---|---|
| 8 | Sobol sampler, MATLAB-Engine batch generation, parquet + metadata, timing log |
| 9 | EDA notebook: coverage, feasibility fraction, mode fractions, sanity plots |
| 10 | SALib global sensitivity → fill assumption register ranking |
| 11 | Weather download + workload profiles |
| 12–13 | Policies A and B annual simulation with **physics model** (full 8760 h if timing allows; else every 3rd hour + note) |
| 14 | Buffer / stretch S5 if ahead |
**DoD W2:** dataset ≥ 32k rows with metadata; Sobol bar chart; baseline annual table for A and B; EDA notebook clean.

### Week 3 — Surrogate + UQ
| Day | Work |
|---|---|
| 15 | Splits + baselines (ridge-poly, 0-D physics) |
| 16 | Monotone GBM + hurdle model for chiller |
| 17 | MLP + residual hybrid; compare |
| 18 | Deep ensemble + quantile GBM; calibration plots; error vs distance |
| 19 | Physics-consistency tests on surrogate; SHAP; MODEL_CARD.md; timing benchmark |
| 20–21 | Buffer; choose final surrogate with written justification in `docs/decisions.md` |
**DoD W3:** acceptance table in §10 filled (pass or explained); false-safe rate reported; model card written.

### Week 4 — Optimization, annual results, app, polish
| Day | Work |
|---|---|
| 22 | Operational optimizer + physics verification + V-OPT grid comparison |
| 23 | Policy C annual runs (3 climates × W32/W40 × 2 workloads) + physics audit |
| 24 | Leakage-optimum study plot; stretch S1 Pareto if time |
| 25 | Streamlit app |
| 26 | README (hero figure, key numbers, validation table, limitations), docs/validation.md final |
| 27 | Full clean-clone reproduction test; CI green; tag `v1.0`; record a 30-s demo GIF |
| 28 | Buffer; write LinkedIn/portfolio summary |
**DoD W4:** all §2 deliverables present; zero constraint violations in policy C physics audit; fresh clone reproduces figures.

**Hypotheses to test (do not pre-write conclusions):** H1 — warm-water operation (W32/W40) removes most chiller hours in Dublin and Ashburn; H2 — an interior optimum in T_fws_set exists because leakage rises as chiller power falls; H3 — optimized hourly control beats fixed warm-water operation by a measurable margin in hot climates; H4 — `gpus_in_series=2` saves pump power but is limited by the downstream GPU's temperature.

## 17. Prompts for Claude Code (use in order; one milestone per session)
**P0 – kickoff**
> Read `SPEC.md` fully. First verify the environment from §0.4 (`python --version` is 3.11.x and the MATLAB bridge test prints 4.0) and stop if either fails. Then create the repository scaffold from §14 (including `pyproject.toml` with the Python pin and a `.gitignore` per §0.6), `CLAUDE.md` from §15, `config/reference_rack.json` from §7, and `scripts/make_property_tables.py` (§5.1); run it and show the 35 °C row. Set up pytest, ruff and the CI skeleton. Don't implement physics yet. Summarize what you created, list what I must check from §0.6, and list any ambiguity you found in the spec.

**P1 – cold plate**
> Implement `coldplate` in MATLAB (`+dcct`) per E1–E6 and E10, with docstrings citing equations and units. Add `matlab.unittest` tests for V1 and the plate part of the golden case (Appendix A). Then port to `src/dcct/physics/coldplate.py` with matching pytest tests. Stop and report results; do not continue to other modules.

**P2 – spreading, TIM, leakage**
> Implement E7–E9 and §5.3 (leakage fixed point with contraction-factor assert). Tests V2, V13 and the full golden-case junction temperature. Produce `reports/figures/plate_R_vs_flow.png` showing R_conv, R_cal, R_base, total vs flow 0.3–3 L/min (V10, both reference definitions).

**P3 – hydraulics**
> Implement §5.4: component Δp models, `size_pump`, pump curve, efficiency, operating point, branch flow split with series plates. Tests: V8 and a hand-checkable 2-branch case. Plot system vs pump curves at s = 0.3…1.0.

**P4 – loop closure**
> Implement §5.5–5.8 and `solve_rack` per §6 with diagnostics. Tests V3, V5, V9 and constraint flags. Produce an energy-flow (Sankey or bar) figure for the design point and print the full output dict for the golden rack case.

**P5 – Python port + cross-check**
> Complete the Python port with identical names/signatures. Implement V6 (1000 random inputs via MATLAB Engine) and V7 with `hypothesis`. Report max relative differences per output.

**P6 – dataset + sensitivity**
> Implement §9: Sobol sampling, batched generation via MATLAB Engine (fallback Python), parquet + metadata, timing log. Then SALib sensitivity and update `docs/assumptions.md` with indices. EDA notebook `02_eda.ipynb`.

**P7 – baseline annual**
> Implement §12 weather download, workload profiles, policies A and B with the physics model. Output the annual table and a monthly stacked-energy figure per climate.

**P8 – surrogate**
> Implement §10 in order (baselines → monotone GBM + hurdle → MLP → residual hybrid → UQ). Fill the acceptance table with all three split types, calibration plots, error-vs-distance, SHAP, physics-consistency tests and MODEL_CARD.md. Recommend the final model with evidence; don't pick by interpolation MAE alone.

**P9 – optimization**
> Implement §11.1 with risk-aware constraint, physics re-verification loop, and the V-OPT brute-force comparison on 20 conditions. Then policy C annual runs + 5 % physics audit. Produce the hero figure and the leakage-optimum figure.

**P10 – app + polish**
> Build the Streamlit app per §13, finalize README per §2, `docs/validation.md`, and run a fresh-clone reproduction. List anything that's still weak or unverified.

## 18. Interview-defence checklist (owner must answer without notes)
1. Why does plate resistance fall with flow if laminar h is nearly constant? (caloric resistance)
2. Fanning vs Darcy friction factor — where would mixing them up show in your results?
3. Why is spreading resistance large in the golden case, and what design changes reduce it?
4. Why can warmer water *increase* total power? (leakage) Show the plot.
5. Why do affinity laws hold for a closed loop, and when don't they here? (laminar plates ⇒ mixed linear/quadratic system curve; efficiency shifts)
6. What is ε-NTU and why use it instead of LMTD here?
7. How did you avoid data leakage in ML, and why the extrapolation split matters for a safety constraint.
8. What is the false-safe rate and why is it more important than MAE?
9. How do you know the optimizer didn't exploit surrogate errors? (physics re-verification + grid ground truth)
10. Which three assumptions matter most (Sobol), and how would you measure them in a lab?
11. What would change with two-phase cold plates or a different coolant?
12. What is the biggest limitation of this model and how would you validate against real hardware?

## 19. References
- Incropera, DeWitt, Bergman, Lavine — *Fundamentals of Heat and Mass Transfer* (ε-NTU, fins, Gnielinski, Hausen).
- Shah, R.K., London, A.L. (1978) — *Laminar Flow Forced Convection in Ducts*, Academic Press.
- Tuckerman, D.B., Pease, R.F.W. (1981) — High-performance heat sinking for VLSI, *IEEE Electron Device Letters* 2(5).
- Lee, S., Song, S., Au, V., Moran, K.P. (1995) — Constriction/spreading resistance model for electronics packaging, *ASME/JSME Thermal Engineering Conf.*
- Lee, P.S., Garimella, S.V. (2006) — Thermally developing flow and heat transfer in rectangular microchannels of different aspect ratios, *Int. J. Heat Mass Transfer* 49.
- Zapater, M. et al. (2013/2015) — Leakage- and temperature-aware server control / cooling management, DATE 2013; IEEE TPDS 2015.
- ASHRAE TC 9.9 — *Thermal Guidelines for Data Processing Environments*, 5th ed. (liquid classes W17–W45, W+).
- Open Compute Project — OAI System Liquid Cooling Guidelines (1.25–2.0 L/min/kW).
- Lakshminarayanan, B. et al. (2017) — Deep ensembles, *NeurIPS*.
- Lundberg, S., Lee, S.-I. (2017) — SHAP, *NeurIPS*.
- Saltelli, A. et al. (2010) — Variance-based sensitivity analysis, *Comput. Phys. Commun.* 181.
- Akiba, T. et al. (2019) — Optuna, *KDD*.
- CoolProp: Bell, I.H. et al. (2014), *Ind. Eng. Chem. Res.* 53.

## 20. Appendix A — Golden case (oracle values)
Computed with the reference script in Appendix B (CoolProp 8.1). **Properties fixed at 40.0 °C for this test only.**

**Inputs:** one GPU plate; Q = 1400 W (no leakage feedback); T_in = 35.0 °C; V = 2.0 L/min; W = L = 60 mm; w_c = 0.30 mm; w_f = 0.20 mm; H_c = 3.0 mm; t_b = 2.0 mm; k_s = 390 W/m·K; A_src = 40 × 40 mm; R_jc = 0.010 K/W; R''_TIM = 0.03 K·cm²/W; Nu model = Hausen.

| Quantity | Value |
|---|---|
| N_ch | 120 |
| D_h | 0.54545 mm |
| α | 0.1 |
| v | 0.30864 m/s |
| Re | 125.66 |
| Pr | 11.052 |
| Gz | 12.626 |
| Nu_fd / Nu | 6.7879 / 7.4809 |
| h | 6663.3 W/m²·K |
| η_fin | 0.68181 |
| A_eff | 0.031614 m² |
| R_conv | 0.0047471 K/W |
| R_cal | 0.0074851 K/W |
| R_base (1-D only) | 0.0014245 K/W |
| R_base (1-D + spreading) | 0.011795 K/W |
| R_TIM | 0.001875 K/W |
| R_plate (lid → inlet) | 0.024027 K/W |
| R_total (junction → inlet) | 0.035902 K/W |
| **T_j** | **85.263 °C** |
| Coolant ΔT | 10.479 K |
| Δp channels (friction only) | 3.5667 kPa |
| ṁ | 0.033664 kg/s |

**Leakage fixed point** (same plate, u = 1, TDP 1400 W, f_leak 0.15, β 0.012, T_ref 85 °C): T_in 25 → T_j 74.36 °C, P 1374.8 W; T_in 35 → 85.29 °C, 1400.7 W; T_in 45 → 96.36 °C, 1430.7 W (κ ≈ 0.08–0.10, ≤ 7 iterations).

**CDU sizing:** 120 kW, TCS 180 L/min PG25 @40 °C, FWS 150 L/min water @30 °C, T_fws_sup 32 °C, approach 3 K → C_tcs = 12.02 kW/K, ΔT_tcs = 9.98 K, C_fws = 10.40 kW/K, C_r = 0.865, ε = 0.8886, NTU = 5.417, **UA_ref = 56.4 kW/K**, T_fws_ret = 43.53 °C.

**Dry-cooler sizing** (cross-flow, both unmixed): 120 kW, FWS 150 L/min water, water in 43.53 °C → out 32 °C, air in 25 °C, air ΔT 10 K → C_w = 10.41 kW/K, C_air = 12.00 kW/K, C_r = 0.867, ε = 0.622, NTU = 1.782, **UA_dc,rated ≈ 18.5 kW/K**.

**Chiller:** η_II 0.5, ΔT_e 5 K, ΔT_c 10 K → COP(18 °C set, 35 °C amb) = 4.47; COP(19 °C) = 4.63 → −3.46 % power per +1 K.

**Dew point** 24 °C / 50 % RH = 12.93 °C.

**Interpretation notes for README:** spreading (0.0118 K/W) is the largest single resistance in this geometry → design lever; R_cal (0.0075) explains most of the flow sensitivity; with W32 water (T_tcs_sup ≈ 35 °C) the GPU sits at ≈85 °C, so W40 water needs more flow or better plates to stay under 90 °C → the optimization is non-trivial.

## 21. Appendix B — Reference oracle script (tests only)
Save as `tests/oracle/golden_case_oracle.py`. **Used only by `tests/test_golden.py` for comparison; never import it from `src/`** (keeps the implementation independent of the oracle).

```python
import math
import CoolProp.CoolProp as CP

def props(fluid, T_C, P=200e3):
    T = T_C + 273.15
    return (CP.PropsSI("D", "T", T, "P", P, fluid), CP.PropsSI("C", "T", T, "P", P, fluid),
            CP.PropsSI("L", "T", T, "P", P, fluid), CP.PropsSI("V", "T", T, "P", P, fluid))

def fRe_fanning(a):
    return 24*(1 - 1.3553*a + 1.9467*a**2 - 1.7012*a**3 + 0.9564*a**4 - 0.2537*a**5)

def Nu_H1(a):
    return 8.235*(1 - 2.0421*a + 3.0853*a**2 - 2.4765*a**3 + 1.0578*a**4 - 0.1861*a**5)

def R_base_lee(A_s, A_p, t, k, h_eff):
    r1, r2 = math.sqrt(A_s/math.pi), math.sqrt(A_p/math.pi)
    eps, tau, Bi = r1/r2, t/r2, h_eff*r2/k
    lam = math.pi + 1/(eps*math.sqrt(math.pi))
    Phi = (math.tanh(lam*tau) + lam/Bi)/(1 + (lam/Bi)*math.tanh(lam*tau))
    psi = (eps*tau + (1 - eps)*Phi)/math.sqrt(math.pi)
    return psi/(math.sqrt(math.pi)*k*r1)

def golden():
    W = L = 0.060; w_c, w_f, H_c, t_b, k_s = 0.30e-3, 0.20e-3, 3.0e-3, 2.0e-3, 390.0
    Q, T_in, V_lpm = 1400.0, 35.0, 2.0
    R_jc, Rpp_TIM, A_src = 0.010, 0.03e-4, 0.040*0.040
    rho, cp, k, mu = props("INCOMP::MPG[0.25]", 40.0)
    Pr = cp*mu/k
    N = int(W/(w_c + w_f)); A_ch = w_c*H_c
    Dh = 2*w_c*H_c/(w_c + H_c); a = min(w_c, H_c)/max(w_c, H_c)
    Vdot = V_lpm/60000; mdot = rho*Vdot; v = Vdot/(N*A_ch)
    Re = rho*v*Dh/mu; Gz = Dh/L*Re*Pr
    Nu = Nu_H1(a) + 0.0668*Gz/(1 + 0.04*Gz**(2/3)); h = Nu*k/Dh
    m = math.sqrt(2*h/(k_s*w_f)); eta = math.tanh(m*H_c)/(m*H_c)
    R_conv = 1/(h*N*L*(w_c + 2*eta*H_c)); R_cal = 1/(mdot*cp)
    R_base = R_base_lee(A_src, W*L, t_b, k_s, 1/(R_conv*W*L))
    R_TIM = Rpp_TIM/A_src
    R_tot = R_jc + R_TIM + R_base + R_conv + R_cal
    dp = 4*(fRe_fanning(a)/Re)*(L/Dh)*rho*v**2/2
    return dict(Re=Re, h=h, R_conv=R_conv, R_cal=R_cal, R_base=R_base, R_TIM=R_TIM,
                R_total=R_tot, T_j=T_in + Q*R_tot, dp_channels_Pa=dp)

if __name__ == "__main__":
    for key, val in golden().items():
        print(f"{key:>16}: {val:.6g}")
```
