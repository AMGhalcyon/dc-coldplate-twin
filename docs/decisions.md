# Decisions log

Project owner: Anish Gangavaram. 'Owner' below means him.

Short ADR-style log of design choices (SPEC §15 rule 10). Newest last.

## D1 — SPEC.md and CLAUDE.md are kept out of the repository
- **Date:** 2026-12-06
- **Decision:** `.gitignore` lists `SPEC.md` and `CLAUDE.md`, so both stay local and are not pushed.
- **Why:** owner preference. This deviates from SPEC §0.8 ("repo contains SPEC.md, the scaffold and CLAUDE.md").
- **Consequence:** the README refers to a local `SPEC.md`; a fresh clone will have neither file.

## D2 — Local MATLAB release is R2026a
- **Date:** 2026-12-06
- **Decision:** develop against MATLAB R2026a (`C:\Program Files\MATLAB\R2026a`), `matlabengine` 26.1 installed in the `dcct` env by the owner.
- **Why:** it is what is installed; within the SPEC §0.4 support window (R2023b–R2026a) with Python 3.11.
- **Consequence:** the CI MATLAB job pins R2023b (oldest supported) as a conservative choice; revisit if licensing or version differences matter.

## D3 — Optional dependency groups in pyproject.toml
- **Date:** 2026-12-06
- **Decision:** all libraries listed in SPEC §14 are declared, but split into `dependencies` (numpy, scipy, pandas, pyarrow, CoolProp, matplotlib), `[ml]` (scikit-learn, xgboost, torch, optuna, SALib, shap), `[app]` (plotly, streamlit, pymoo) and `[dev]` (pytest, pytest-cov, hypothesis, ruff). Since D27, SALib is in `dependencies`.
- **Why:** torch and friends are large and not needed before Week 3; keeps Day 1 install and CI fast.
- **Consequence:** `pip install -e ".[dev,ml,app]"` installs everything. No library outside the SPEC §14 list was added (pytest-cov is the one dev-tool addition, for the 80 % coverage target).

## D4 — MATLAB and V6 CI jobs are manual-dispatch only
- **Date:** 2026-12-06
- **Decision:** CI job 1 (ruff + pytest) runs on push/PR; jobs 2 (MATLAB tests) and 3 (V6) run only via `workflow_dispatch`.
- **Why:** no MATLAB tests exist yet, and licensing on GitHub-hosted runners is unconfirmed (SPEC §14). The workflow's MATLAB action inputs are untested until first run.
- **Consequence:** flip job 2 to automatic once it passes a manual run.
- **Outcome (2026-12-07):** manual dispatch run 47772434106 passed: R2023b installed on `ubuntu-latest` without licensing problems (public repo), `matlab/tests` 16 passed / 0 failed. Job 2 now runs on push/PR; job 3 (V6) stays manual until Day 6.
- **Watch:** setup-matlab logged "MATLAB R2023b is not supported on 'ubuntu:resolute'" (`ubuntu-latest` is now Ubuntu 26.04). It installed and ran anyway, but this may break without notice. If it does, pin the job's `runs-on` to an older Ubuntu image or raise `release`.

## D5 — ruff pep8-naming (N) rules disabled
- **Date:** 2026-12-06
- **Decision:** ruff selects `E, F, I, UP, B` only; the `N` group is off.
- **Why:** SPEC §15 rule 5 requires unit-suffixed mixed-case names (`T_C`, `T_K`, `V_tcs_lpm`), which `N802/N803/N806` flag. The spec's naming rule takes precedence.

## D6 — Config defaults added from Appendix A and a baseline topology
- **Date:** 2026-12-06
- **Decision:** `reference_rack.json` gains `gpus_in_series = 1` (baseline: four GPU plates in parallel) and a `design` block (TCS 180 L/min, T_fws_sup 32 °C, dry-cooler air in 25 °C, air ΔT 10 K) taken from SPEC Appendix A.
- **Why:** SPEC §7 gave no default for the topology; Appendix A gives the sizing numbers. Owner chose topology 1 as the baseline; topology 2 stays a sampled/decision variable (§9).
- **Consequence:** `v_fws_design_lpm` (150) stays at the top level from Day 1; the design block does not duplicate it.

## D7 — Property-table CSV precision
- **Date:** 2026-12-06
- **Decision:** `scripts/make_property_tables.py` writes full double precision (`repr(float)`); grid 0–80 °C step 0.5 K at 200 kPa; no extrapolation (consumers must raise on out-of-range).
- **Why:** identical inputs for MATLAB and Python (SPEC §5.1).

## D8 — Cold-plate regime guard is laminar-only for now
- **Date:** 2026-12-07
- **Decision:** `coldplate` uses the laminar equations (E3–E4) below `Re_laminar_max` (2000); between 2000 and `Re_turbulent_min` (3000) it still uses them and sets `regime_flag = "transitional"`; above 3000 it raises (`dcct:coldplate:turbulent` / `ValueError`).
- **Why:** SPEC §5.2 asks for Gnielinski + Petukhov above Re 3000 and a linear blend in between, but those equations are not yet derived in `docs/physics.md`. Owner chose to defer them. Golden-case Re is 126, and plate flows of 0.3–3 L/min give Re ≈ 19–190 at 40 °C, far below the guard.
- **Consequence:** nothing extrapolates silently. Add the turbulent branch and the blend once they are written up; the "transitional" values are laminar values, not a blend.
- **Operating envelope:** worst plausible operating point (topology 2, s_tcs = 1, ≈7 L/min per plate, 75 °C) gives Re ≈ 860, so the guard is not reached in the §9 dataset.
- **Bias if the flag is ever set:** laminar values under-predict h in transitional flow (T_j conservative) but under-predict friction (Δp non-conservative). Constraint C6 treats a flagged plate as a violation.
- **S1 design sweep (§11.2):** Re = 2ρV̇ / (μ·N_ch·(w_c + H_c)), so few, short, narrow channels with thick fins can exceed Re 3000 inside the manufacturing bounds. The optimizer must catch the turbulent error and mark that design infeasible rather than crash, or the turbulent branch must be implemented first.

## D9 — props and load_config arrive with the cold plate; coldplate takes properties as input
- **Date:** 2026-12-07
- **Decision:** `props(fluid, T_C)` (CSV linear interpolation, errors out of range) and `load_config(path)` exist in both languages from Day 2. `coldplate(plate, fluid, V_plate_m3s)` receives a property struct/dict rather than a temperature.
- **Why:** the golden case fixes properties at 40.0 °C; reading them from the shared CSV keeps MATLAB and Python inputs identical. Keeping `coldplate` free of temperature iteration makes it a pure function of geometry, properties and flow.
- **Consequence:** evaluating properties at the mean bulk temperature (SPEC §6) is the caller's job (branch/solver code, Day 3+).

## D10 — Round-off guard on the E1 channel count
- **Date:** 2026-12-07
- **Decision:** `N_ch = floor(W/(w_c + w_f) + 1e-9)` (`N_CH_FLOOR_TOL`, named constant in both implementations).
- **Why:** for geometries where the ratio is an exact integer (60 mm / 0.5 mm = 120), floating-point round-off could otherwise floor it to one channel fewer. This matters for the §11.2 design sweep.
- **Consequence:** numerical only; E1 is unchanged. A ratio genuinely within 1e-9 below an integer rounds up, which is physically meaningless at that scale.

## D11 — Day 3 function split, leakage fixed point and the V13 envelope
> The solver details below (fixed-point iteration, start point, κ check per iterate, iteration counts) are **superseded by D13**. The function split, the runaway flagging and the V13 envelope still stand.
- **Date:** 2026-12-08
- **Decision:**
  - `spreading(A_src_m2, A_p_m2, t_b_m, k_s_WmK, h_eff_Wm2K)` implements E7. It takes plain arguments, so the V2 limits can be tested directly.
  - `plate_thermal(plate, fluid, V_plate_m3s)` builds the E7–E9 chain on top of `coldplate`. Properties are fixed by the caller, as in D9.
  - `leakage(T_in_C, R_total_KW, u, gpu_tdp_W, leak)` solves §5.3 by plain fixed-point iteration on E9:
    - It starts from T_j0 = T_in + u·TDP·R_total.
    - It checks κ = β·P_leak·R_total at every iterate.
    - It stops when |ΔT_j| < `leakage.tol_K` (1e-6 K). Above `leakage.max_iter` (50) it raises.
  - All of this is the same in MATLAB and Python.
- **Thermal runaway:** κ ≥ 1 means there is no steady state. `leakage` raises `ThermalRunawayError` (Python, a `ValueError` subclass) or `dcct:leakage:thermalRunaway` (MATLAB). The message reads "no steady state: thermal runaway (a real GPU would throttle)". **`solve_rack_batch()` must catch this and flag the point (`runaway = true`), not crash.** This is owner direction; it applies from Day 4 on.
- **V13 envelope (owner, 2026-12-08):**
  - The Day 3 V13 test covers 0.5–3 L/min per plate. The pump minimum is ≈ 0.67 L/min per plate. The grid also covers T_in 15–55 °C and u 0.3–1, with properties at 40 °C.
  - Worst point: 0.5 L/min, T_in 55 °C, u 1. It takes 16 iterations at κ 0.34; T_j is 153 °C, far outside C1.
  - At 0.3 L/min, u = 1, it takes 24–37 iterations (T_in 25–35 °C), and at T_in ≥ 45 °C it runs away. A test pins the 45 °C runaway.
  - The full V13 check runs over the §9 dataset in Week 2.
- **Appendix A leakage text:** "κ ≈ 0.08–0.10" is checked at 2 significant figures; the computed values are 0.0796 / 0.0908 / 0.1037. "≤ 7 iterations" depends on the oracle's unstated start point and stopping rule; the computed counts are 7 / 6 / 8. Iterations are therefore checked against the V13 limit of 20. The solver was not tuned to hit 7. T_j and P match Appendix A to 0.1 %.

## D12 — E7 stays Lee et al.; known overestimate is documented
- **Date:** 2026-12-08
- **Decision:** keep E7 exactly as in SPEC §5.2 and Appendix A (owner decision).
- **Known bias:** Lee's maximum formula overestimates the exact series by 31 % (+3.9 K on T_j before leakage feedback, +4.2 K after) at the golden case. It is conservative. The exact series and FE checks are deferred to V14 (S5).
- **Evidence:** `tests/test_spreading_exact.py` (Python only; the series lives in `tests/oracle/spreading_series.py`, never in `src/`):
  - The exact axisymmetric series converges: 20k and 40k terms agree to < 1e-6. Lee/exact = 1.307 at the golden case.
  - Lee ≥ exact over ε = 0.3–0.9 × t_b = 1–4 mm at the golden h_eff.
- **Consequence:** golden T_j stays 85.263 °C. Plate-size and base-thickness sweeps (S1) are biased toward small plates and thin bases: with Lee a 40 × 40 plate looks ≈ 4.6 K better than 60 × 60, against ≈ 0.8 K with the exact series. This is listed in the README Limitations.

## D13 — Leakage coupling: exact runaway test + bracketed Newton (replaces the fixed-point iteration)
> The Newton solver below is **superseded by D14** (Brent / fzero). The exact runaway test and its evidence still stand.
- **Date:** 2026-12-08
- **Decision:** `leakage` no longer uses the plain fixed-point iteration named in SPEC §5.3. It now does two things:
  1. **Exact existence test first.** With h(T_j) = T_in + P_gpu(T_j)·R_total − T_j convex, a steady state exists if and only if T_in < T_in_runaway = T_κ1 − R_total·P_dyn − 1/β, where T_κ1 = T_ref − ln(R_total·β·f_leak·TDP)/β is the point where κ = 1. Otherwise it raises `ThermalRunawayError` / `dcct:leakage:thermalRunaway`. T_in_runaway is returned as a margin diagnostic.
  2. **Newton from T_in inside the bracket [T_in, T_κ1].** Convexity makes the iterates rise monotonically without overshoot, with κ < 1 throughout. A round-off guard keeps iterates below T_κ1. It stops on a step below `tol_K`, at most `max_iter`. The equations are unchanged; only the solution method changed. Derivation: physics.md §5.3.
- **Why:** owner asked for an airtight treatment of the near-runaway case. The fixed-point iteration was not airtight:
  - It contracts by κ per step and hit the 50-step cap at κ ≈ 0.75 although a steady state existed. The only fixes were a larger cap or mislabelling those cases as runaway.
  - Its per-iterate κ ≥ 1 check false-alarmed when the start lay above the root. With β = 1/K, T_in 35 °C and R 0.036 K/W a stable steady state exists (T_j 77.8 °C), yet it raised.
  - CLAUDE.md rule 6 and SPEC §6 require bracketed root finding.
- **Evidence:**
  - Appendix A points are unchanged: T_j 74.359 / 85.289 / 96.365 °C, now in 4 iterations each.
  - The V13 grid peaks at κ ≤ 0.34 and ≤ 5 iterations.
  - Within 1e-9 K of the threshold (R 0.01–1 K/W, u 0–1): ≤ 21 iterations, κ < 1, |h| < 1e-6 K. Just above it, runaway is always raised.
  - MATLAB ↔ Python spot check: worst rel. diff 1.7e-16, identical iteration counts.
  - Tests in both languages: the exact threshold (±1e-6 K), the β = 1 no-false-alarm case, and the f_leak = 0 limit.
  - Input validation added: 0 ≤ f_leak < 1, β ≥ 0.
- **Consequence:** `leakage` returns one extra field, `T_in_runaway_C`. The κ < 1 assertion of SPEC §5.3 still holds and is still reported (now guaranteed by construction). `tol_K` is now the Newton step tolerance. Revert = restore the D11 iteration; the tests pinning the false-alarm and near-threshold cases would then fail.

## D14 — Leakage coupling: Brent / fzero on the concave residual (replaces D13's Newton)
- **Date:** 2026-12-08
- **Decision (owner):** `leakage` solves h(T) = T − T_in − R_total·P_gpu(T) with a bracketed root finder: `scipy.optimize.brentq` in Python and `fzero` in MATLAB, on [T_in, T*].
  - T* = T_ref + ln(1/(β·R_total·f_leak·TDP))/β is the point where κ = 1 and h is at its maximum.
  - **Runaway is decided in closed form, before any solve:** T_in ≥ T_in_runaway = T* − R_total·P_dyn − 1/β. This is equivalent to h(T*) ≤ 0. `solve_rack_batch` flags runaway = true from this test alone, so there is no "no convergence" category.
  - **No feedback (β·f_leak = 0):** T_j = T_in + R_total·(P_dyn + f_leak·TDP), with no solve.
  - **Tolerance:** absolute `tol_K` = 1e-9 K, `max_iter` = 100 (config).
    - brentq's `xtol` is already absolute.
    - fzero's TolX is relative: it stops when the half-bracket ≤ 2·TolX·max(|T|,1). So `leakage.m` sets TolX = tol_K/(4·max(|T_in|,|T*|,1)), which bounds the error at tol_K.
  - **New outputs:** `feedback_gain` = 1/(1 − κ) = dT_j/dT_in, plus κ at the root.
  - **V13 criterion:** "root found in bracket and κ < 1 at the root". This replaces the iteration-count criterion.
  - The equations and golden values are unchanged; only the method in §5.3 changed.
- **Two deviations from the owner's wording, both deliberate:**
  1. **The runaway boundary counts as runaway** (≥, not >). At T_in = T_in_runaway the two roots merge at T* with κ = 1, so the gain 1/(1 − κ) is infinite and the point is marginally stable. Calling it runaway keeps κ < 1 strict at every returned root, so `feedback_gain` is always finite.
  2. **β = 0 with f_leak > 0 is not T_in + R·P_dyn.** Leakage is then a constant f_leak·TDP, so T_j = T_in + R_total·(P_dyn + f_leak·TDP). The owner's formula is the f_leak = 0 case. Both cases are tested.
- **Why (Brent vs D13 Newton, measured):**
  - **Accuracy:** identical. Over 415 points (0.3–3 L/min; T_in −10 to 100 °C and 1e-3 K / 1e-6 K below runaway; u 0–1), max |T_j(Brent) − T_j(Newton)| = 3.4e-10 K.
  - **Robustness:** Brent's convergence on a valid bracket is guaranteed by the algorithm. Newton's no-overshoot property needed a convexity argument plus a round-off guard, which is our proof obligation, not the library's.
  - **Rules:** Brent satisfies CLAUDE.md rule 6 and SPEC §6 ("Brent/fzero with bracket. No unbracketed Newton") literally, with standard library calls and no hand-written iteration.
  - **Cost:** Brent takes more steps (brentq median 19, max 27 vs Newton median 12, max 17 at tol 1e-9 K). It is about 6× slower per call (10.6 vs 1.8 µs at the golden case). This is irrelevant at our scale: 10⁵ calls ≈ 1 s.
  - **Parity:** Newton ran the same arithmetic in both languages (bit-identical, equal iteration counts). brentq and fzero are different Brent implementations, so iteration counts differ and T_j agrees only to the tolerance. Measured V6 worst |ΔT_j| = 2.5e-12 K, worst rel. diff 1.9e-12, well inside 1e-8. Iteration counts and `residual_K` are excluded from V6.
  - **Verdict:** Brent is the better default. It is simpler to trust and is compliant by construction, at a speed cost that does not matter.
- **Review fixes (2026-12-08, owner-approved after a three-agent review):**
  - **Rounding guard.** Within 1–3 ulps below T_in_runaway, the closed-form threshold and the solver round differently: the root came out with κ = 1.0000000000000002 (gain −4.5e15, returned silently) or κ = 1.0 exactly (ZeroDivisionError). `leakage` now raises runaway whenever κ ≥ 1 at the root, consistent with the ≥ boundary above. Tested at the exact threshold and 1–3 ulps below it in both languages.
  - `ThermalRunawayError` is now a `RuntimeError`, not a `ValueError`, so that a future `except ValueError` for bad input in `solve_rack_batch` cannot swallow runaway.
  - Non-finite T_in is rejected as bad input. T* uses −ln(κ_ref) instead of ln(1/κ_ref), which overflowed for denormal κ_ref. MATLAB's TolX is floored at eps so fzero always terminates when T* ≫ T_j (β → 0).
  - Worst case seen: 64 brentq iterations at 1e-13 K below the threshold (cap 100).
- **Consequence:** `tol_K` 1e-6 → 1e-9 and `max_iter` 50 → 100 in `config/reference_rack.json` (assumptions.md). Revert = restore the D13 Newton loop; all tests except the non-convergence one would still pass.

## D15 — Day 4 hydraulics: CPU branch, lagged properties, 1-D split, tight pump bracket
- **Date:** 2026-12-08
- **Reviews cited below** (both commissioned by the owner, 2026-12-08, carried out with AI assistance): **review B** is an adversarial code review of D15/D16; **review C** is a literature review of the Day 4 ASSUMED parameters.
- **Decision (owner choices marked):**
  - **CPU branch (owner):** each tray has one CPU branch of `cpus_per_tray` (2) plates in series, using the GPU plate geometry (`cfg.plate`, ASSUMED). Heat is Q = u·`cpu_power_W` per plate. Only the coolant rise is tracked; there is no CPU junction model (SPEC §5.3: "CPUs: constant power × u").
  - **Properties lagged (owner):** every Day 4 function takes fluid properties as an input (the D9 pattern). The `fluids` argument holds `tcs` (loop) and `gpu`/`cpu` (one `props` dict per series position; a struct array in MATLAB). Day 5 `solve_rack` updates them in its outer loop at the mean bulk temperatures (SPEC §6 step 2). Day 4 tests and the figure use PG25 at 40 °C.
  - **Flow split as one 1-D root.** All GPU branches are identical, so `branch_network` solves Δp_gpu(x) = Δp_cpu(V̇_tray − n_br·x) for the per-GPU-branch flow x on [0, V̇_tray/n_br]. This is SPEC §5.4's equal-Δp split, posed so that no branch curve needs inverting. Existence and uniqueness: physics.md §5.4.
  - **Tight operating-point bracket.** `pump_operating_point` brackets the flow on [0, V_upper], where V_upper is the plate-free operating point: the pump curve against the fixed components only, itself a bracketed root on [0, run-out flow]. Plates only add Δp, so the root lies below V_upper.
    - Why: the natural bracket [0, run-out flow] evaluates the tray at the run-out flow, where pump Δp = 0 (≈ 500 L/min at s = 1, i.e. 28 L/min per tray). The split's x = 0 endpoint then sends the whole tray flow through the CPU branch. Hot PG25 has Re ≈ 132 per L/min per plate at 80 °C, so that trial point reaches Re ≈ 3700 and trips the D8 turbulence guard, although the solution is laminar.
    - With V_upper the worst trial point stays laminar. At s = 1, V_upper is 246.2 L/min at 40 °C (13.7 L/min per tray). At 80 °C it is 255.0 L/min (14.2 per tray), higher because the hot loop has less component Δp (m = 0.2, D18; density factor, D19). The worst trial point there is Re ≈ 1871, a 1.60× margin.
    - A genuinely turbulent solution still raises when `branch_thermal` evaluates the plate at the solved flow.
  - **Pump sized once** on the config's baseline topology (`gpus_in_series` = 1) at `pump.T_size_C` = 40 °C. Topology 2 uses the same pump hardware (224 L/min at s = 1). V_BEP = V_design (ASSUMED; owner-approved, D18).
  - **Solver tolerance:** `hydraulics.tol_m3s` = 1e-15 m³/s absolute (brentq `xtol`; fzero TolX scaled as in D14), `max_iter` 100.
    - Both solvers stop within tol of the root (brentq: xtol + 4·eps·|x|; fzero: 4·TolX·max(|x|,1) with TolX = tol/4, D14). The split solves for the GPU-branch flow x, so the CPU flow y = V̇_tray − n_br·x carries up to n_br·tol.
    - Over s ∈ [0.3, 1] and T 0–80 °C the smallest y is 5.77e-6 m³/s (topology 1, s = 0.3, 0 °C, with m_HX = 0.2 and the density factor, D19). The bound there is 4·1e-15/5.77e-6 = 6.9e-10 relative per language, 1.4e-9 between MATLAB and Python: inside V6's 1e-8.
    - The bound stays inside V6 for s ≥ 0.1 (6.0e-9 between languages at 0 °C) and exceeds it below s ≈ 0.07 (1.03e-8); both re-measured with D19.
    - Tightened from 1e-14 after review B (2026-12-08). The old value guaranteed only about 7e-9 per language and 1.4e-8 between them, above V6. It passed only because Brent converges far inside its bound (review B measured 5.5e-10).
  - **Series plates carry one mass flow** (review B, 2026-12-08).
    - A branch flow V̇ is the volume flow at the branch's first plate. Plate k sees V̇_k = V̇·(ρ_1/ρ_k), in both `branch_network` (Δp sum) and `branch_thermal` (E9 rise).
    - Before the fix every plate saw the same V̇, so ṁ_k = ρ_k·V̇ changed along the branch. With fluids at 30 and 60 °C, the second plate's rise was off by ρ_1/ρ_2 − 1 = 1.65 % and the branch energy balance by 0.83 %.
    - The ratio is computed first, and ρ/ρ is exactly 1. With equal properties V̇_k == V̇ bit for bit, so every Day 4 number is unchanged; a test pins this.
    - This fixes the series chain only. The tray split still balances volume (n_br·x + y = V̇_tray), which is the Day 5 item below.
- **Evidence:**
  - Sizing point (2.0 L/min/kW = 240 L/min, 40 °C; not the 180 L/min CDU design point): Δp 153.9 kPa = manifolds 15.0 + CDU HX 67.1 + filter 17.8 + tray piping 44.4 + plates 9.6 (6.2 %). a0 = 200.1 kPa, a2 = 2.886e9 Pa/(m³/s)², W_pump = 1184 W at η 0.65 and η_mot 0.80 (D18). None of these depend on m_HX, since sizing is at `pump.T_size_C` = 40 °C = T_mu_ref.
  - Split at design: 2.89 L/min per GPU plate, 1.76 L/min per CPU branch.
  - MATLAB ↔ Python spot check: 12 operating points (s 0.3/0.65/1, both topologies, 40/70 °C) plus 24 branch chains, and 6 operating points plus 12 chains with a different fluid at every series position. Every output except iteration counts and residuals is compared; validation.md V6 has the current worst differences.
- **Consequence:** new functions `lpm_to_m3s`, `component_dp`, `plate_dp`, `branch_network`, `rack_components_dp`, `system_dp`, `size_pump`, `pump`, `pump_operating_point` and `branch_thermal` in both languages. New config blocks `hydraulics` and `pump` (assumptions.md).
- **Known constraint violation (owner review, 2026-12-08): the sizing point breaks C5.**
  - At 240 L/min the 50 mm rack manifold (SPEC §5.8, ASSUMED) runs at 2.04 m/s, above the 2.0 m/s limit. C5 allows at most 235.6 L/min in the supply manifold.
  - **The C5 flag depends on temperature.** Warmer coolant has lower viscosity and density, so the loop Δp falls and the flow at a given speed rises. Topology 1 at s = 1, supply and return manifolds (m_HX = 0.2, D19; return at the 120 kW design heat):

    | T_tcs_sup | V̇ at s = 1 | Supply velocity | Supply flagged above | Return flagged above |
    |---|---|---|---|---|
    | 25 °C | 234.0 L/min | 1.99 m/s | never | never (1.99 m/s) |
    | 40 °C | 240.0 L/min | 2.04 m/s | s ≈ 0.983 | s ≈ 0.979 |
    | 60 °C | 245.8 L/min | 2.09 m/s | s ≈ 0.960 | s ≈ 0.956 |

    Topology 2 (224.2 L/min at s = 1, 40 °C) stays below the limit at 25–60 °C supply; its return manifold reaches 2.0 m/s at s = 1 from about 71 °C supply (return 78.7 °C). Above about 72 °C supply the return leaves the PG25 table (Day 5 item below), so no flag speed is quoted there.
  - **The return manifold is the worst case.** It carries the same ṁ at the hotter return temperature, so lower ρ and higher velocity: +0.35 % at 25 °C to +0.46 % at 60 °C for topology 1 at s = 1 and the 120 kW design heat (+0.38 to +0.49 % for topology 2). The rise scales with the heat load, so it is smaller at u < 1. C5 must be checked on the return manifold (Day 5).
  - This is not a code bug; the C5 flag will catch it.
  - The diameter is deliberately not changed to make it pass (CLAUDE.md rule 3).
  - physics.md §5.4 has the numbers.
- **Open for Day 5** (all closed on Day 5: decisions.md D20 items 3–7, 10, 11):
  - **Conserve mass, not volume, in the split** (owner review). Once branches carry their own lagged properties, PG25 ρ differs by 0.43–0.64 % per 10 K (20–70 °C) and the n_br·x + y = V̇_tray balance breaks V5 at 1e-6.
    - Split on ṁ. Each plate's V̇ for its Δp is already ṁ/ρ_k (series fix above); what remains is to balance ṁ at the tray inlet instead of V̇.
    - Mix the tray return by enthalpy, T_mix = Σṁc_pT/Σṁc_p, and update properties per series position.
    - **Simpler equivalent (owner):** all branches start at the same supply temperature. Measure x and y at the tray-inlet density ρ_in instead of each first plate's mean-temperature density; then n_br·x + y = V̇_tray conserves mass exactly, and plate k gets V̇_k = V̇_br·ρ_in/ρ_k. This is equivalent to conserving ṁ, with one less concept to explain.
  - **Conserve mass at loop level too** (owner review). At design heat V̇_tcs changes by 0.35–0.65 % between supply and return (25–60 °C supply, 246 down to 180 L/min). If one function forms ṁ from ρ(T_sup) and another from ρ(T_mean), the V5 energy balance at 1e-6 fails for the same reason as the split.
    - ṁ_tcs is the primary loop variable. V̇_tcs is reported at T_tcs_sup, the pump's location (the CDU pump sits on the supply side, SPEC §4), and that V̇ is used for the pump curve and the lumped components.
    - Open detail: return-side components (return manifold, CDU HX TCS side) carry ṁ_tcs at ρ(T_tcs_ret). C5 must use that velocity (bullet below); whether their Δp also uses it is a Day 5 choice (≤ 0.65 % in V̇).
  - **C5 on the return manifold**, which is the worst case (C5 bullet above).
  - **Return temperatures above the property table.** At T_tcs_sup = 80 °C and design heat the return reaches about 87 °C, outside the PG25 table (0–80 °C); `props` raises rather than extrapolate. At s = 1 the return leaves the table from about 72 °C supply, and from lower supply temperatures at lower flow. Day 5 must flag or bound this.
  - Pump heat into the fluid (SPEC §5.7).
  - Runaway flagging in `solve_rack_batch` (D11).
  - FWS pump: the C7 s_fws flag and W_pump,fws in P_cool (D17).
  - **Speeds outside C7** (review B; re-measured at tol 1e-15, m_HX = 0.2 and with the density factor (D19), pump sized at 40 °C). Neither can happen inside C7 [0.3, 1], and no Day 4 caller goes outside it. Day 5 must reject or flag them before calling `pump_operating_point`, which today only requires 0 < s < ∞.
    - **s > 1, hot coolant: false turbulence error.** Every split evaluates x = 0, which sends the whole tray flow through the CPU branch. That trial point trips the D8 guard (Re > 3000) from s ≈ 1.58 at 80 °C and s ≈ 2.19 at 60 °C; nothing trips up to s = 3 at 40 °C. The thresholds are the same for both topologies, since the CPU branch is the same. The solved flows are laminar. Inside C7 the margin at 80 °C is 1.58× in speed (1.60× in Re at s = 1).
    - **Tiny s: wrong answer reported as converged.** The absolute tolerance swamps the flows. At s = 1e-6 the CPU branch flow returns 0 and V_tcs is 11 % low; at s ≤ 1e-8 V_tcs = 0. Results are correct to s = 1e-5. The guaranteed V6 bound holds only for s ≥ 0.1 (tolerance bullet above).

## D16 — Quadratic plate mode exists only for V8
- **Date:** 2026-12-08
- **Decision:** `hydraulics.plate_dp_model` = "quadratic" replaces E10 with Δp_plate = E10(V_ref)·(V/V_ref)², V_ref = `plate_dp_V_ref_lpm` (2 L/min). V8 also sets the CDU HX exponent to n = 2, so the whole system curve is c·V². (m stays at 0.2; it has no effect, because V8 runs at μ = μ_ref.)
- **Why:** SPEC §8 V8 says "set plates to quadratic mode". The real system is not pure quadratic: laminar channel Δp is linear in V. The affinity-law check needs a system that is.
- **Consequence:** the default stays "physical". Measured V8 deviation from s³ is 2.2e-16 relative (1 ulp; 2.3e-12 at the earlier tol_m3s = 1e-14) over s = 0.3…1.0, against a criterion of 0.5 %. In physical mode affinity breaks: at s = 0.3 the flow is 66.7 L/min, not 72 (SPEC §18 Q5).

## D17 — FWS pump: sized at 180 L/min, V_BEP 180, s_fws in C7
- **Date:** 2026-12-08
- **Decision (owner):**
  - **System curve:** single quadratic, Δp_sys = 150 kPa × (V̇/150 L/min)² (SPEC §5.4; `fws_pump.dp_sys_design_Pa`, `v_fws_design_lpm`).
  - **Sizing point 180 L/min at 216 kPa** on that curve (`fws_pump.V_sizing_lpm`), with the TCS pump's rule: a0 = `shutoff_ratio` × 216 kPa = 280.8 kPa, a2 = (a0 − Δp_sp)/V̇_sp².
  - **V_BEP,fws = 180 L/min** (= sizing flow). **This changes an earlier decision:** physics.md §5.4's draft FWS subsection and D15's open item had the pump sized, and V_BEP set, at 150 L/min, so s_fws = 1.2 at V_fws_frac = 1.2. That draft was replaced before any commit.
  - **C7 gains s_fws ∈ [0.3, 1]**, alongside s_tcs ∈ [0.3, 1] and s_fan ∈ [0.1, 1] (SPEC §5.8 updated). The flag itself is Day 5 work.
  - **Efficiency and motor parameters shared with the TCS pump** (`pump.eta_max` 0.65, `eta_min` 0.2, `eta_motor_vfd` 0.80 (D18; was 0.90), `shutoff_ratio` 1.3; SPEC §5.4 "same structure").
  - **Speed solved in closed form.** On the FWS loop the flow (V_fws_frac × 150 L/min) is the decision variable, so `fws_operating_point` solves for the speed: a0·s² − a2·V̇² = c·V̇² gives s_fws = V̇·√((a2 + c)/a0). This is exact, so no root find is involved and SPEC §6's bracketed-root rule does not apply. A speed outside C7 is returned, not raised.
  - `size_fws_pump` returns the same field names as `size_pump` (`V_design_m3s`, `dp_design_Pa` hold the sizing point), so the generic `pump` evaluates both pumps.
- **Why:** SPEC §9 samples V_fws_frac up to 1.2. A pump sized at 150 L/min would need s_fws = 1.2 there. Sizing at 1.2 × 150 = 180 L/min keeps the whole sampled range at s_fws ≤ 1 without capping V_fws_frac.
- **Evidence:**
  - Sizing: Δp_sp = 216 kPa, a0 = 280.8 kPa, a2 = 7.2e9 Pa/(m³/s)², run-out flow at s = 1 = 180·√(13/3) = 374.7 L/min.
  - Since c = Δp_sp/V̇_sp², (a2 + c)/a0 = 1/V̇_sp², so s_fws = V̇/V̇_sp = V_fws_frac/1.2, V̇/s = V̇_BEP and η = η_max at every flow. Hence W ∝ V_fws_frac³: 721.2 W at 150 L/min (0.0025 m³/s × 150 kPa/(0.65 × 0.80)), 1246.2 W at 180 L/min (η_mot, D18).
  - Over V_fws_frac = 0.4…1.2: worst relative deviation of W/W(1.0) from V_fws_frac³ is 2.2e-16, of s_fws from V_fws_frac/1.2 is 2.2e-16, of η from η_max is 0. s_fws spans 1/3…1, inside C7. `test_fws_pump.py`, `TestFwsPump.m`.
  - MATLAB ↔ Python: `size_fws_pump`, `fws_operating_point` and `fws_system_dp` at V_fws_frac 0.4…1.2, every output bit-identical (worst rel. diff 0).
- **Consequence:** new functions `fws_system_dp`, `size_fws_pump`, `fws_operating_point` in both languages (Python in `pump.py`, beside the TCS pump whose `pump` they reuse). New config block `fws_pump` (assumptions.md). W_pump,fws now available for P_cool (Day 5).

## D18 — Owner decisions on the Day 4 assumptions review (review C, see D15)
- **Date:** 2026-12-08 (owner)
- **Decision:**
  1. **CDU HX viscosity exponent m = 0.2 (approved; was 0, the Day 4 config default; SPEC §5.4 gives the form but no value).**
     - For a fixed-geometry component, dimensional analysis gives Δp = ρv²·F(Re) with Re = ρvD/μ. The local exponents are n = 2 + d ln F/d ln Re and m = −d ln F/d ln Re, so n + m = 2.
     - The HX's n = 1.8 therefore requires m = 0.2; m = 0 was internally inconsistent. Approved for consistency, not for its effect on the optimizer.
     - A test enforces n + m = 2 for every lumped component.
     - The same analysis gives a density factor (ρ/ρ_ref)^(1−m), which the original SPEC §5.4 power law omitted. For PG25 relative to 40 °C it is +0.7 % at 25 °C, −1.1 % at 60 °C and −2.4 % at 80 °C (n = 2 components; ρ^0.8 for the HX). Modelled since D19 (owner).
  2. **Motor + VFD efficiency `pump.eta_motor_vfd` = 0.80, sourced (rated load; owner).** It replaces SPEC §5.4's 0.90 (local SPEC.md updated to 0.80). The TCS and FWS pumps share it.
     - η_mot = η_motor·η_VFD. DOE Motor Systems Tip Sheet #11 gives η_system = η_VFD·η_motor·η_equipment, where η_equipment is the pump's η.
     - Motor: 84.1 %, the IE3 4-pole 50 Hz minimum at 1.1 kW (IEC 60034-30-1:2014, for sinusoidal supply; Table 1 of the ABB note).
     - Drive: 95 %, a typical PWM VFD at 100 % load (DOE Tip Sheet #11 Table 1, from Saftronics, Inc.). This is the table's smallest drive, 5 hp; efficiency falls with drive size in that table, so 95 % is an upper estimate for a drive matched to 1.1 kW. Status: LITERATURE (assumptions.md): the motor value is read through ABB's reproduction of the IEC table, and the 1.1 kW rating and 100 %-load column are modelling choices.
     - 0.841 × 0.95 = 0.799 ≈ 0.80 at rated load.
     - Sizing check: shaft power at the sizing point is V̇·Δp/η = 0.004 m³/s × 153.9 kPa/0.65 = 0.95 kW for the TCS pump and 0.003 m³/s × 216 kPa/0.65 = 1.0 kW for the FWS pump at 180 L/min, so a 1.1 kW (1.5 hp) motor fits both. The FWS pump therefore uses the same motor size and the same IEC/DOE sources, and its η_mot is LITERATURE too.
     - Held constant: part-load losses are not modelled. Only the drive has part-load data: the drive alone drops to 0.92 at 50 % load (0.77 combined, s ≈ 0.8) and 0.80 at 12.5 % (0.67 combined, s ≈ 0.5). The motor's 84.1 % is a rated-load minimum, and motor part-load efficiency is not in the sources, so the real value is lower still and low-load W is optimistic.
  3. **Low-speed pump-efficiency correction (declined).**
     - η depends on V̇/s only (affinity), so η is speed-independent along a quadratic system curve.
     - Real small pumps lose efficiency at low speed. Review C's Sârbu–Borza estimate is +1.5 % W for the TCS pump at 180 L/min (s = 0.76, 40 °C) and +7.4 % at s = 0.3. These are ratios, so η_mot cancels.
     - Recorded as a known limitation (assumptions.md, physics.md §5.4).
  4. **Tray-piping friction exponents n ≈ 1.85, m ≈ 0.15 (declined).** Keep n = 2, m = 0, the form-loss limit, which also satisfies n + m = 2. There is no hose geometry to justify the friction-dominated pairing.
  5. **Best-efficiency flow = sizing flow (approved; re-confirmed on the corrected band, 2026-12-08).** V_BEP = 240 L/min (TCS) and 180 L/min (FWS, D17).
     - Over s = 0.3–1 (C7) and T_tcs_sup = 17–80 °C (SPEC §9 T_fws_set ≥ 15 °C plus the 2–5 K CDU approach range), with m_HX = 0.2, the density factor (D19) and the pump sized at 40 °C, V̇/s is 0.86–1.04 × V_BEP for topology 1 (η ≥ 0.637) and 0.71–0.99 × V_BEP for topology 2 on the same pump (η ≥ 0.594 at 17 °C, s = 0.3). Every point is inside the 70–120 % of BEP preferred operating region commonly cited for ANSI/HI 9.6.3 (secondary web sources, see Sources; the standard itself was not consulted), but topology 2's cold, slow corner sits at the edge (0.706 at 17 °C, s = 0.3).
     - Alternatives rejected. V_BEP changes only η, so only W_pump; flows, temperatures and constraints do not depend on it. The V_BEP that maximises mean η over both topologies (227 L/min) raises mean η from 0.6455 to 0.6474 and cuts summed W by 0.08 % (per point −2.4 % to +0.9 %). That is far below the unmodelled part-load η_mot (item 2) and the declined low-speed correction (+7.4 % at s = 0.3). Any such optimum depends on how the envelope is weighted (topology 1 only 236, both 227, maximin 210 L/min), so it would be fitted to the model's own output (CLAUDE.md rule 3). V_design is the value the selection itself defines.
     - Topology 2's lower η is a real cost of reusing topology 1's pump (D15) and stays visible to the optimizer.
     - The FWS pump sits at V_BEP exactly (D17).
     - History: review C's band (0.90–1.005, η ≥ 0.644) was at m_HX = 0, topology 1 only; the first correction (0.89–1.02 / 0.76–0.96) covered 25–60 °C only; the second (0.89–1.04 / 0.76–0.99) covered 25–80 °C and missed the cold end of the sampled envelope.
- **Evidence (PG25, pump sized at 40 °C):**
  - m_HX = 0.2 changes nothing at 40 °C (μ = μ_ref): a0, a2, the sizing point and the physics.md operating-point flows are unchanged, and the golden tests pass unmodified.
  - Away from 40 °C (with the density factor, D19): Δp_sys at 180 L/min is 96.1 kPa at 25 °C and 84.2 kPa at 60 °C (89.8 at 40 °C). V̇(s = 1) is 234.0 / 240.0 / 245.8 L/min at 25 / 40 / 60 °C. Before D19 these were 95.5 / 85.1 kPa and 234.6 / 244.8 L/min.
  - η_mot 0.90 → 0.80 scales every electrical pump power by 0.90/0.80 = 1.125: TCS 1052 → 1184 W at s = 1; FWS 641.0 → 721.2 W at 150 L/min and 1107.7 → 1246.2 W at 180 L/min.
  - D15's Re margin, smallest CPU flow and turbulence-trip speed were re-measured at m_HX = 0.2 and again with the density factor (D19); the values are in D15.
  - V_BEP band and alternatives (item 5): computed with D19 on a 1 K × 0.05 grid (T_tcs_sup 17–80 °C, s 0.3–1), both topologies, pump sized at 40 °C. The extremes are at 17 °C, s = 0.3 (low) and 80 °C, s = 1 (high).
- **Sources:**
  - Motor: IEC 60034-30-1:2014, read in its reproduction as Table 1 of ABB technical note 9AKK107319 EN 05-2018 (the standard's IE3 50 Hz table is Table 7 in the 2025 edition). Edition 2.0 (2025-12) lists no change to the IE3 tables; the 84.1 % row was not checked in either edition.
  - Drive: U.S. DOE AMO, Motor Systems Tip Sheet #11, "Adjustable Speed Drive Part-Load Efficiency", DOE/GO-102012-3730, November 2012, Table 1, read in the original PDF.
  - Preferred operating region (item 5): ANSI/HI 9.6.3, *Rotodynamic Pumps – Guideline for Operating Regions* (Hydraulic Institute). The 70–120 % of BEP figure comes from secondary web pages found by search: Wilo ("the Hydraulic Institute typically defines the POR as the flow rates between 70 to 120 percent of the BEP flow rate"), the cleanest tie to HI; Pumps & Systems, "Pump Selection: Understanding Manufacturer Family Performance Charts, Part 1" (Feb 2026 issue, per Part 2), which adds 80–120 % for specific speeds above 4,500 (U.S. customary), not applicable to a small radial-impeller CDU pump; WaterWorld, "Centrifugal Pump Flow Operating Regions and Impact on Reliability". Title and the 70–120 % statement checked 2026-12-08 in search excerpts; full articles and the standard not read. Plausibility check only.
  - V_BEP plausible range (assumptions.md): Pumps & Systems, "target selections at around 85% of BEP", pumpsandsystems.com/defining-optimal-centrifugal-pump-selection-operation (title not shown on the fetched page).
  - All three are web documents that OpenAlex and alphaXiv do not index; they were found by web search.
  - Low-speed correction: Sârbu, I., Borza, I. (1998), "Energetic optimization of water pumping in distribution systems", *Periodica Polytechnica Mechanical Engineering* (OpenAlex W2540507611), 42(2), pp. 141–152; Eq. (8), η₂ = 1 − (1 − η₁)(n₁/n₂)^0.1, checked against the original (OCR text layer). Review C's form uses η₁ = eta_max = 0.65, giving η₂ = 1 − 0.35·s^−0.1.
- **Consequence:**
  - Config: `hydraulics.cdu_hx_tcs.m` 0 → 0.2 and `pump.eta_motor_vfd` 0.90 → 0.80.
  - Tests: the FWS power values pinned in the tests are the hand-derived 721.15 and 1246.15 W (0.0025 m³/s × 150 kPa/(0.65 × 0.80), and × 1.2³). The formula check reads η from config. There is a new test for n + m = 2.
  - Docs: assumptions.md rows (m, η_mot for TCS and FWS, V_BEP, pump efficiency vs speed); README Limitations (pump-power bullet) and Sources (IEC, DOE, Sârbu–Borza, ANSI/HI 9.6.3); physics.md §5.4 (η_mot, low-speed limitation, V̇_BEP band; owner review); D15 and D17 numbers (W, C5); local SPEC.md §5.4 η_mot 0.90 → 0.80.

## D19 — Lumped loop components carry the density factor
- **Date:** 2026-12-08 (owner delegated the choice after an AI-assisted review of the D18 open item, then accepted it)
- **Decision:** the SPEC §5.4 component law becomes Δp = Δp_ref·(V̇/V̇_ref)^n·(μ/μ_ref)^m·(ρ/ρ_ref)^(1−m), for the manifolds, CDU HX (TCS side), filter and tray piping/QDs. ρ_ref and μ_ref are the loop fluid at `hydraulics.T_mu_ref_C` (40 °C), where the Δp_ref values hold, so no new constant. This changes a SPEC equation.
- **Why:**
  - It is the other half of the derivation D18 already uses. Fixed geometry gives Δp = ρv²F(Re); with F ∝ Re^−m, Δp ∝ ρ^(1−m)·V^(2−m)·μ^m. D18 kept the μ part (n + m = 2, enforced by a test) and dropped the ρ part, which was inconsistent.
  - Limits check out: form losses (m = 0, K constant) give Δp ∝ ρV̇², the full first power; the laminar limit (m = 1) gives ρ⁰, correct because laminar friction does not depend on ρ.
  - The plates already carry ρ physically (E10 port losses, b = K·ρ/2A²). Without the factor, the QD form losses (the same K·ρv²/2 physics) did not.
  - Like m = 0.2, it is for consistency, not for its effect on the optimizer.
- **Evidence (PG25, pump sized at 40 °C):**
  - At 40 °C nothing changes, bit for bit (ρ/ρ_ref = 1.0 exactly): a0, a2, the operating-point table (31/146/1184 W), V8 (2.2e-16), the golden tests and the figure.
  - Δp_sys at 180 L/min, topology 1: +0.59 % at 25 °C, −0.98 % at 60 °C, −2.10 % at 80 °C (smaller than the bare factor because the plates already carry ρ).
  - V̇(s = 1), topology 1: 234.6 → 234.0 (25 °C), 244.8 → 245.8 (60 °C), 248.2 → 250.3 L/min (80 °C). W at most +0.35 % (80 °C: 1200.3 → 1204.5 W). Topology 2 moves by about the same fractions.
  - D15's margins shrink slightly: Re margin 1.62× → 1.60×, turbulence-trip speeds 1.59/2.20 → 1.58/2.19, smallest CPU flow 5.80e-6 → 5.77e-6 m³/s (the tolerance bound stays 6.9e-10).
  - The FWS loop is unaffected: its system curve is a property-free c·V̇² (D17).
- **Consequence:**
  - `component_dp(V_m3s, comp, mu_Pas, mu_ref_Pas, rho_kgm3, rho_ref_kgm3)` in both languages; `rack_components_dp` passes the loop and reference ρ. No other caller.
  - Tests: the power-law test passes ρ = ρ_ref; new density-factor tests (m = 0: ×1.1 → 44 kPa; m = 0.2: ρ ratio 2 → 2^0.8; m = 1: no ρ dependence) and a rack test at 60 °C (manifolds 15 kPa·ρ60/ρ40, CDU HX with all three factors), mirrored in MATLAB.
  - The 70 °C V6 spot-check points change. The MATLAB ↔ Python parity was re-run after D19: worst rel. 1.31e-15 (12 operating points, 24 chains) and 0 on the mixed-fluid set (validation.md V6). MATLAB suite 85/85, pytest 260 at 100 % coverage.
  - Docs: assumptions.md `tcs_fluid`, `T_mu_ref_C`, m, solver-tolerance (5.77e-6) and V_BEP rows; D15 (V_upper, Re margin, smallest CPU flow, C5 table, Day 5 speeds) and D18 evidence and band re-measured with the factor; physics.md §5.4 equation, density bullet and C5 table (owner review); validation.md V6; README limitation removed; local SPEC.md §5.4 formula.

## D20 — Day 5 loop closure: enthalpy secant, bypass dispatch, property-range status, FWS pump heat

Owner decisions of 2026-12-10 (items 1–4), my design choices (items 5–12), and the findings Day 5 produced (items 13–16). Mirrored in the local SPEC.md §5.1, §5.6 and §5.7.

1. **Mean c_p is an enthalpy secant (owner).**
   - h(T) is the exact integral of the linearly interpolated c_p column of `data/properties/{pg25,water}.csv`: piecewise quadratic on each 0.5 °C interval, cumulative node values, h(0 °C) = 0. The inverse is closed form per interval (cancellation-free root). Both languages pick the interval the same way and cap it at the last interval.
   - Every outlet temperature comes from h⁻¹(h(T_in) ± Q/ṁ). Only caloric terms use c̄p = Δh/ΔT: R_cal = 1/(ṁ c̄p) (`cp_cal` in the property struct) and the ε-NTU capacity rates. ρ, k, μ and Pr stay at the component's mean temperature (`props_mean`).
   - Why: with c_p at each component's mean temperature, the plate rises and the CDU duty disagreed by up to 2.5e-5 relative, against V5's 1e-6. Now the per-plate rises sum to the CDU duty to round-off (test: a 20 K rise at 30–60 °C). The golden tests are unchanged (properties fixed at 40 °C).
2. **A bypass holds T_fws_sup = T_fws_set (owner; SPEC §6 step 5).**
   - Modes: `free` = dry cooler alone, with or without bypass; `partial` = dry cooler at s_fan = 1 plus chiller trim; `chiller` = T_amb ≥ dry-cooler inlet, fans off, W_fan = 0, the chiller takes the full load.
   - The coil outlet before mixing is reported (`T_coil_out_C`). `coil_freeze_risk` flags T_coil ≤ 0 °C; it never raises. Coil freezing is not modelled (README limitation; real units use glycol or drain down).
3. **Out-of-table temperatures raise `PropertyRangeError(ValueError)` (owner).** MATLAB keeps `dcct:props:outOfRange`. This applies on any outer-loop iterate too; nothing is clamped or extrapolated. `solve_rack_batch` keeps the row with status `out_of_property_range`, NaN outputs, `converged = false` and C4 = 1 (counted infeasible). Status counts and shares go to `attrs["status_summary"]` (MATLAB `UserData.status_summary`), the Day 8 metadata sidecar.
4. **FWS pump heat W_pump,fws·η_mot enters the FWS water between the CDU outlet and the dry-cooler inlet (owner).** 721 W × 0.80 = 577 W at 150 L/min (0.48 % of 120 kW); 997 W at 180 L/min. Whole-plant V5: P_IT + TCS pump heat + FWS pump heat = dry-cooler duty + chiller duty.
5. **One volume-flow reference: the TCS supply.** V̇_tcs is measured at T_tcs_sup (pump = tray inlet); ṁ_tcs = ρ_sup·V̇_tcs is the loop variable. New `fluids["sup"]`: `branch_network` measures x and y at ρ_sup and gives plate k V·ρ_sup/ρ_k; `rack_components_dp` converts V·ρ_sup/ρ_tcs. With equal properties every ratio is exactly 1, so all Day 4 numbers are bit-identical.
6. **Lumped components use loop-mean properties** (`fluids["tcs"]` at (T_sup + T_ret)/2). C5 uses the return-manifold velocity ṁ/(ρ_ret·A), the worst case (D15).
7. **TCS pump heat enters at the pump**, after the CDU: T_tcs_sup = h⁻¹(h(T_cdu,out) + W·η_mot/ṁ). Q_other (8.4 kW, not scaled by u) is added to the return (SPEC §4).
8. **Sizing uses fixed property temperatures**, like Appendix A: CDU and dry cooler with PG25 at `cdu.T_props_tcs_C` = 40 °C and water at `cdu.T_props_fws_C` = 30 °C; the TCS pump at `pump.T_size_C` on the baseline topology (D15). `solve_rack` redoes the sizing each call (cheap), so its signature stays `solve_rack(inputs, cfg)`.
9. **Bypass and partial roots.** Bypass: bracketed root on the coil flow share b ∈ [0, 1] with Q_dc(b) = Q_need. The coil water capacity uses the secant c̄p over [T_set, T_in] (a refinement of the plan's inlet c_p: both stay inside the table even when the coil outlet does not). Partial: bracketed root on T_dc,out ∈ [T_set, T_in] with the secant c̄p over [T_out, T_in]. All energy totals use h.
10. **Speeds.** s_tcs outside C7 [0.3, 1] → `ValueError` (closes D15's open small-s item; the dataset and optimizer stay inside C7). s_fws = V_fws_frac/1.2 is flagged by C7, not rejected. s_fan is in [0.1, 1] by construction; s_fan = 0 (chiller mode) is not a C7 violation.
11. **Batch statuses.** `ThermalRunawayError` → `runaway`, C1 = 1, infeasible. `PropertyRangeError` → item 3. `ConvergenceError` (carries the residual history) → `not_converged`, flags NaN. Any other exception propagates.
12. **C1 margin 0 by design; C3 class input.** C1 margin `T_j_margin_K` = 0 by design, not a placeholder (owner, 2026-12-11): dataset labels and the false-safe rate use physics truth (T_j_max ≤ 90 °C); the risk margin lives only in the optimizer (§11.1: T̂_j + z·σ̂ ≤ 90 °C). C3 takes an optional `w_class` input (default `constraints.w_class` = W32). The W-class limits (17/27/32/40/45 °C) were checked by web search against secondary sources only (README Sources); the ASHRAE text was not read.
13. **Finding: the golden rack runs in `partial` mode.** The dry cooler is sized for exactly 120 kW at 43.53 °C inlet and 25 °C air. The solved load is P_IT 119.87 kW + TCS pump heat 0.41 kW + FWS pump heat 0.58 kW = 120.86 kW, so s_fan = 1, Q_dc = 120.56 kW and the chiller trims 301 W (16 W electrical, COP 18.8). Not tuned: the sizing follows Appendix A, and item 4 is what pushes the load over the rating.
14. **Finding: Appendix A's C_w = 10.41 kW/K is a rounding slip.** Water at 30 °C and 150 L/min gives 10.404 kW/K, which is what reproduces its C_r = 0.867 and NTU 1.782 (tests pin 10404 at 1e-4).
15. **V9 criterion: per-quantity scale (owner, 2026-12-10).** Finding: with every tolerance tightened 100×, W_chiller_W moved 9.1e-6 relative at golden (16.0699 → 16.0701 W) and 2.6e-5 at T_amb 24.97 °C (5.70 W), against SPEC's plain 1e-6 relative. Cause: Q_trim is a small difference of two ~120 kW quantities, so its relative sensitivity is unbounded as Q_trim → 0; the absolute change is 1.5e-4 W, about 1e-9 of P_total.
    - Criterion: |Δx| ≤ 1e-6·scale_x. Powers (W_pump_tcs, W_pump_fws, W_fan, W_chiller, P_IT, P_cool, P_total): scale = P_total of that case, which also covers exact zeros (free cooling, fans off). Temperatures: scale = T in kelvin (relative error in °C is ill-defined near 0 °C). Flows, pressures, speeds, pPUE, Re (and κ): scale = \|own value\|.
    - Why: a plain relative test judges a near-zero power against itself, so it fails on well-converged solutions near a mode boundary; the plant-scale test still catches any change that matters to P_total. Tolerances are unchanged (`solver.tol_K` stays 1e-6 K).
    - Result: worst scaled change 8.9e-8 (Re_max) over 18 cases; the plain relative changes stay reported in validation.md V9 as information. One shared helper, `dcct.physics.compare` (`output_scale`, `scaled_errors`, `relative_changes`; MATLAB twins `+dcct/output_scale.m`, `scaled_errors.m`, `relative_changes.m`), for V9 and Day 6's V6. V9 runs in both languages (MATLAB worst 2.0e-7, s_fan). Mirrored in the local SPEC.md §8 V9 row.
16. **Evidence.**
    - Golden rack (`scripts/golden_rack.py`): 16 iterations; T_j_max 84.30 °C, T_tcs_sup 35.04 °C, T_tcs_ret 45.02 °C, T_fws_ret 43.57 °C, V_tcs 179.5 L/min, Δp 89.8 kPa, P_cool 4254 W, pPUE_cool 1.0355, all flags clear. Energy residuals: plates 1e-13 W, tray mix 2e-12 W, CDU 1e-10 W, loop and plant 0.0072 W (6e-8 of Q, the 1e-6 K loop tolerance).
    - V5 holds at 64 Sobol points (default suite) and at 1024 (`pytest -m slow`, 126 s, about 60 ms per call).
    - MATLAB ↔ Python: 14 `solve_rack_batch` rows (golden, 12 Sobol, 1 runaway), worst rel. 3.7e-12 (T_j_max); statuses, modes and iteration counts identical. After D21/D22: 3.6e-12 over 16 rows (D22).
- **Review of items 5–13 (AI-assisted, at owner request, 2026-12-11; owner-approved 2026-12-11, item 12 reworded per owner).** No veto; every choice is kept. Evidence for the three the owner flagged:
  - **Item 6, loop-mean properties for the lumped components: keep.** Giving each component its own temperature instead (CDU HX over T_ret → T_cdu,out, filter at T_sup, manifolds half at T_sup and half at T_ret, tray piping at the loop mean) changes Δp_sys by +22 Pa = 0.024 % at golden and +10 Pa = 0.072 % at a 27 K rise (s_tcs 0.3, T_fws_set 40 °C). The CDU HX, the largest and the only viscosity-sensitive component (m = 0.2), spans the same temperatures as the loop (means 40.01 vs 40.03 °C at golden). The filter's position in the loop is not in SPEC §4 (assumed at the CDU outlet). Bracketing the other way, all components at T_sup or all at T_ret moves Δp_sys by ±0.9 % (golden) and ±1.9 % (27 K rise), so the choice is not irrelevant, but the loop mean is the right single value.
  - **Item 10, s_tcs outside C7 raises: keep.** Outside C7 the Day 4 hydraulics fail in known ways (D15): above 1, a false turbulence error from s ≈ 1.58 at 80 °C; at tiny s, a wrong answer reported as converged (the guaranteed tolerance bound holds only for s ≥ 0.1). Between 0.1 and 0.3 the numbers are sound, so raising there is an envelope choice, not a numerical necessity; a single rule at the C7 bound is simpler than a second, wider one. SPEC §9 samples s_tcs inside C7 and the optimizer bounds are C7, so nothing legitimate is rejected. Consequence: from `solve_rack`, C7 can trip only on s_fws.
  - **Item 12, C1 margin 0: by design (owner, 2026-12-11; reworded in item 12).** C1 is the physics-truth label; the risk margin belongs to the optimizer (§11.1). The golden rack has 5.70 K of headroom. C3 at golden sits exactly at the W32 limit (32 °C, not violated because the test is strict >).
  - **Item 13, golden rack in `partial` mode: keep Appendix A's sizing (120 kW, no pump heat).** Sizing for the design load including pump heat (120 kW + 413 + 577 W) would raise UA_dc by only 0.15 % (18,537 → 18,566 W/K) and W_fan,rated to 3024.8 W, and the golden rack would run `free` at s_fan 0.9989 instead. Either way the golden rack sits on the free/partial boundary, because the design point is defined as the dry cooler alone just meeting the duty at 25 °C. Keeping Appendix A keeps the sizing reproducible against the SPEC's published numbers (UA 18.5 kW/K, ε 0.622, NTU 1.782), and the boundary is now handled by the V9 scaled criterion. A real selection would add margin (typically more than the 0.8 % pump heat); that is a scope change for the owner, not made here.
  - Items 5, 7, 8, 9, 11: no concerns. Item 5 is exact (Day 4 numbers bit-identical at equal properties); item 7 follows SPEC §4/§5.7; item 8 matches Appendix A; item 9's brackets are guaranteed (physics.md §5.6); item 11 keeps every row and never hides a bug.
  - Day 5 hand energy balance (SPEC §16 owner check), done by the owner: physics.md "Day 5: full-rack energy balance by hand"; both balances close, worst deviation 0.002 %.
- **Code-review fixes (2026-12-11).** (M1) `cp_mean` splits Δh at the table nodes instead of differencing two cumulative enthalpies, so spans of a few ulps keep full precision; before the fix u = 0 crashed (division by zero) and 1-ulp spans returned 4096 J/kg·K. (M2, L1) `solve_rack` validates 0 ≤ u ≤ 1, V_fws_frac > 0, 0 < RH_room ≤ 1, whole `gpus_in_series` ≥ 1 and a known `w_class` before solving. (L2) MATLAB `solve_rack` silences the sizing prints of `size_pump`/`size_fws_pump` (`evalc`); standalone calls still print. (L3) The MATLAB non-convergence error carries no history (documented). (L4) `relative_changes` uses the same NaN rule as `scaled_errors`. V9 also runs in MATLAB (18 cases, worst scaled 2.0e-7).
- **Consequence:** new `cdu_hx`, `drycooler`, `chiller`, `constraints` and `solve_rack` modules in both languages (MATLAB private `property_table`, `brent_root`); new config blocks `cdu`, `drycooler`, `solver`, `constraints`, `golden_rack_inputs`, plus `fws_fluid` and `chiller.min_lift_K` (assumptions.md); `pytest -m slow` marker; validation.md V3, V5, V9; `dcct.physics.compare` (item 15).

## D21 — CDU film-property correction (μ, c_p, k)
- **Date:** 2026-12-11 (owner, after an AI-assisted check of the viscosity-only proposal)
- **Decision:** each CDU side's film resistance is scaled by f = (μ/μ_ref)^(n − 1/3)·(c_p/c_p,ref)^(−1/3)·(k/k_ref)^(−2/3), from Nu ∝ Re^n·Pr^(1/3) and h = Nu·k/D, with n = 0.7 (the exponent is computed as n − 1/3 = 0.36667, not rounded). 1/UA = (1/(2·UA_ref))·[(ṁ_h,ref/ṁ_h)^n·f_h + (ṁ_c,ref/ṁ_c)^n·f_c]/φ_UA. Properties are taken at each stream's mean temperature (lagged in `solve_rack`, like the caloric c̄p). References: the properties at the design-point stream means, TCS 39.990 °C and FWS 37.767 °C, derived in `size_cdu` (no config key).
- **Why:**
  - Same consistency logic as D18's m = 0.2: the flow exponent n = 0.7 already assumes a Re^0.7 film, and the same correlation carries the property dependence. Without it the model biases against warm water by about 0.2–0.4 K of approach.
  - References at the design stream means, not at the Appendix A sizing temperatures (40 / 30 °C). With a 30 °C water reference the design point itself moves (UA +2.8 %, approach 2.965 K), because the real FWS mean at design is 37.77 °C. With the stream means, f = 1 exactly at the design point and the sizing stays bit-identical to Appendix A.
  - Full film scaling, not μ alone: the c_p^(−1/3)·k^(−2/3) part is ±2–3 % against ±12–19 % from μ, and it costs nothing to include.
- **Evidence** (design flows and the 120 kW design duty, properties at the given stream means; approach = Q/(ε·C_min) − Q/C_tcs):

  | Stream means TCS/FWS | UA, no correction | Approach, no correction | f_tcs, f_fws | UA with D21 | Approach with D21 |
  |---|---|---|---|---|---|
  | 25/20 °C | +0 % | 2.936 K | 1.1944, 1.1865 | −16.00 % | 3.328 K |
  | 39.99/37.77 °C (design) | +0 % | 3.001 K | 1, 1 | 0 | 3.001 K |
  | 55/50 °C | +0 % | 3.052 K | 0.8659, 0.9077 | +12.76 % | 2.824 K |

  - Golden rack: f_tcs 0.99975, f_fws 0.99985 (stream means 40.01 / 37.78 °C); UA 56,335 → 56,346 W/K; solved temperatures move by < 1e-4 K, so the printed golden values are unchanged. The loop contraction falls from 0.469 to 0.457 (a warmer return thins both streams and raises UA: a new negative feedback path), still 16 passes.
- **Consequence:**
  - New `film_factor(p, p_ref, n, n_Pr)` in both languages. `cdu_hx(T_tcs_in_C, T_fws_in_C, m_tcs_kgs, m_fws_kgs, props_tcs, props_fws, sized, cfg)` takes the two `props_mean` results in place of the two caloric c_p (it reads `cp_cal` from them) and returns `film_tcs`, `film_fws`. `size_cdu` also returns `T_ref_tcs_C`, `T_ref_fws_C`, `props_ref_tcs`, `props_ref_fws`. New config key `cdu.Pr_exponent` = 1/3 (assumptions.md).
  - Tests (both languages): film factor exactly 1 at the reference means, so UA = UA_ref bit for bit; design-point approach 3.0 K within the sizing tolerance (0.1 %); Appendix A sizing unchanged (the existing test); the full-scaling formula; colder streams lower UA and warmer raise it.
  - Mirrored in the local SPEC.md §5.5; physics.md §5.5, §6 and the hand balance updated.

## D22 — Partial or chiller-only: the cheaper one
- **Date:** 2026-12-11 (owner, after the code review found a ≈3 kW step in P_cool at T_amb = T_dc,in)
- **Decision:** when the dry cooler alone cannot meet the load (Q_dc(s_fan = 1) < Q_need with T_amb < T_dc,in), `dispatch_fws` compares (A) s_fan = 1 plus chiller trim against (B) fans off with the chiller taking the full load, and uses the one with lower W_fan + W_chiller; a tie stays A. A is `partial`, B is `chiller`. T_amb ≥ T_dc,in stays `chiller`. s_fan is not optimised in `free` mode or inside `partial`: the Carnot-fraction COP is optimistic at low lift (18.8 at 8 K), so a full fan/chiller trade-off would favour the chiller for model reasons.
- **Why:** both options share T_set and T_amb, hence the same COP, so W_A = W_B at the switch and P_cool is continuous there. The switch sits where the fans stop paying for themselves: W_fan,rated = Q_dc(1)/COP.
- **Evidence** (`solve_rack`, bisection on T_amb to 1e-13 K):
  - Golden rack (T_set 32 °C, u = 1): free → partial at T_amb 24.953 °C; partial → chiller at **40.689 °C** (before D22: at T_amb = T_dc,in ≈ 43.63 °C). P_cool is 20,315.9 W on both sides, step 0.000 W (the old step was ≈ 3 kW).
  - Other cases, all with a 0.000 W step: u 0.6, switch at 35.94 °C; u 0.3, 32.02 °C; u 0.2, 30.53 °C; T_set 20 °C, 28.55 °C.
  - **A step remains at very low load (by the rule above; not changed).** At u = 0 the partial window has gone: the mode goes free → chiller at T_amb 30.96 °C, and P_cool drops from 4,235.6 to 2,896.0 W (−1,339.6 W). At the edge of free mode the fans run at s_fan = 1 (3 kW), while the chiller alone would need less, and free mode is not compared with the chiller. The step is downward (the chiller side is cheaper). u = 0.2 still has a partial window (29.78–30.53 °C).
- **Consequence:** `dispatch_fws` calls `chiller` (both languages). Tests (both languages): chiller-only chosen at 39.5 °C air for a 40 °C inlet; W_fan + W_chiller continuous across the switch (1e-6 W); golden `solve_rack` switch at 40.69 ± 0.01 °C with P_cool continuous to 0.05 W. Mirrored in the local SPEC.md §5.6; physics.md §5.6; README.

## D23 — Day 6: V6 cross-check harness, and V7 restated for pump speed
- **Date:** 2026-12-11 (owner)

### V6 (MATLAB ↔ Python)
- **Sample:** 1024 scrambled Sobol points (2^10, V5's seed 20261210, ranges in `config/sampling_bounds.json`) plus 7 edge rows: golden; golden at T_amb 40.68 and 40.70 °C (D22 switch) and at 24.94 and 24.96 °C (free/partial switch); one runaway; one out_of_property_range. Generated in Python, because base MATLAB has no `sobolset`.
- **Exchange:** one Parquet file in, one out (`parquetread`/`parquetwrite` are base MATLAB; no new dependency). Locally `scripts/v6_cross_check.py` drives MATLAB through the engine (`dcct.bridge.matlab_engine.run_matlab`). CI job 3 calls `matlab/scripts/v6_matlab_batch.m` through `matlab-actions/run-command`, because engine licensing on hosted runners is not confirmed.
- **Pass rule:** status, mode, converged, C1–C7, coil_freeze_risk and feasible match exactly; the 20 numeric outputs pass `scaled_errors` ≤ 1e-8 (D20 item 15). Plain relative changes are information only. Iteration counts are excluded (D14).
- **Result:** PASS, 1031 cases (1029 ok, 1 runaway, 1 out_of_property_range; 676 free, 160 partial, 193 chiller). Worst scaled error 3.0e-12 (kappa_max), worst plain relative change 3.8e-10 (W_chiller_W). Per output: `reports/v6_cross_check.csv`. The local run (R2026a) takes about 15 min, mostly MATLAB (about 0.6 s per solve).

### V7 (monotonicity)
- **SPEC's original claim "T_j_max falls with s_tcs" is false in this model.** Over the first 253 solvable V6 Sobol points:

  | s_tcs grid | Points where T_j_max rises somewhere | Largest rise |
  |---|---|---|
  | 3 speeds (0.3, 0.65, 1.0) | 12 (u 0.12–0.45) | 0.245 K |
  | 8 speeds (step 0.1) | **21 = 8.3 %** (u 0.10–0.57, V_fws_frac 0.40–0.75) | 0.346 K above the minimum (median 0.041 K) |

  The 3-speed count undercounts. The T_j minimum falls at s_tcs 0.5–0.9 across those 21 points; at the reported point (u 0.25, T_fws,set 15 °C, V_fws_frac 0.4375) it is near 0.6, with T_j 36.179 °C at s = 0.5 and 36.367 °C at s = 1.0.
- **Mechanism** (`docs/physics.md` §6): with a water-side-limited CDU the return is pinned, T_ret − T_fws,set ≈ Q/(ε·C_fws), and T_j − T_ret ≈ P·R_fix + (P/ṁ_gpu − Q_tot/ṁ_tot)/c_p rises with flow whenever a GPU's heat per unit flow is below the loop average. At the reported point, V_fws_frac = 1.0 turns the +0.188 K into −1.469 K and Q_other = 0 turns it into −0.393 K: it needs both. Q_other has no flow of its own (SPEC §4), so the model probably overstates the effect (README limitation).
- **Restated check:** T_j_max − T_tcs_sup falls with s_tcs. On the same 253 points at 8 speeds (step 0.1): **0 reversals, smallest drop 0.175 K per step** (median of the per-point smallest drops 0.67 K). At 3 speeds (step 0.35): 0 reversals, smallest drop 0.84 K.
- **V_fws_frac added:** T_j_max falls with it, which the surrogate's −V_fws_frac constraint relies on. No reversal: 0 of 256 points at 8 flows (smallest drop 0.012 K per step), and the tests below.
- **Directions:** T_j_max rises with u, T_fws_set, R''_TIM and falls with V_fws_frac; T_j_max − T_tcs_sup falls with s_tcs.
- **Tolerance:** pass if the hot-side value minus the cool-side value ≥ −2·`solver.tol_K` (derivation in validation.md V7). Not a new number.
- **Failure rule (both languages):** a runaway or out_of_property_range hot point passes (T_j → ∞); the same on the cool point alone fails; both failing gives no information.
- **Tests:** Python `hypothesis`, steps ≥ 1 % of the input's range, 25 examples per input (300 under `-m slow`), `derandomize=True`. MATLAB: fixed +5 % pairs (downwards at the top of a range) on the 16 stored Sobol points, now in `matlab/tests/sobol_cases16.m`.
- **Consequence:** SPEC §10's monotone-GBM constraints drop −s_tcs (+u, +T_fws_set, +R''_TIM, −V_fws_frac remain). The optimizer must not assume full pump speed gives the lowest T_j. Local SPEC.md §8 V7 row and §10 updated.

## D24 — Day 7: V11 and V12 report definitions
- **Date:** 2026-12-12 (owner choices, amended the same day after the owner's review; drafted with AI assistance)
- **V11 definition:** SPEC §8 gives only "~0.02 °C/W" for the total plate resistance, and the source's definition is unknown, so every definition is shown: base plate → coolant (R_base + R_conv, no TIM or R_jc; caloric term excluded or R_cal/2; R_base as Lee, exact centre, exact source average) and the model's own (inlet or mean, without or with TIM).
- **V11 flow:** the golden GPU-plate flow only (2.18 L/min, rebuilt from the solved temperatures with loop-mean properties). No reference flow is known. Band: a factor 1.5 either side of 0.02 K/W (0.0133–0.0300), a two-sided reading of SPEC §8.
- **V11 verdict:** At the golden flow (2.18 L/min), the plate is 0.58–1.26× of 0.02 K/W across all definitions tried (the model's own, inlet-referenced with Lee spreading: 1.17×), and within the factor-1.5 band in all but one. If the reference means base plate → coolant, conduction + convection, no TIM (caloric term excluded or mean-referenced), it is 0.58–1.00×: at or below 0.02 K/W, and below the band only with exact source-average spreading and no caloric term (0.58×). The reference's definition and contact area are unknown, so this is a magnitude check only.
- **Lee accuracy (documentation only; D12 is not reopened):** Lee et al. report their closed forms to be within ±10 % of exact results, without saying where the largest errors occur (Yovanovich et al. 1998, p. 173). At the golden plate (ε 0.667, τ 0.059, Bi 5.1) the centre formula (E7) is +36.5 % on the spreading term (+30.7 % on R_base) against the exact series, while Lee's area-average formula (eq. 27) is −4.2 % (−3.3 % on R_base). Source: Yovanovich, Culham & Teertstra (1998), *IEEE Trans. CPMT-A* 21(1), 168–176, doi:10.1109/95.679046, eqs. 27–30 and p. 173. Reproduced with the oracle.
- **Oracle:** `R_base_exact_avg_KW` adds the source-area average of the exact series (each term × 2·J1(δ_n ε)/(δ_n ε)); the centre value is unchanged. Golden plate (2.0 L/min, 40 °C): centre 0.009024, average 0.006963 K/W. Tests only, never imported from `src/`.
- **V12 definition:** the fall in chiller power per +1 K of T_fws_set at fixed duty and T_amb, by a central difference (±0.5 K), next to the closed form 1/T_evap + 1/lift. Points where the 3 K lift clip touches the difference are omitted from the figure.
- **V12 result:** 2.69 %/K at conventional chilled water (7 °C / 35 °C, lift 43 K), inside the 2–3 %/K rule; 3.47 %/K at 18 °C / 35 °C (lift 32 K), above it. The excess comes mainly from the smaller lift at warm setpoints, and its size depends on ΔT_c (ASSUMED 10 K): 3.05 %/K at 15 K, 2.73 %/K at 20 K. Constant η_II is a secondary, unverified contributor.
- **Source status:** Uptime Intelligence Update 433 (Bizo, 12 Nov 2025), subscription only; not read. The ~0.02 °C/W value is as given in SPEC §8; its definition (which resistances, flow, coolant reference) is unknown. 2–3 %/K (Johnson Controls via Data Center Dynamics) and LBNL-58635: read in full by the owner. DOE Chillers Fact Sheet: read; its table is cited as DOE Hospital Energy Alliance, Chillers Fact Sheet (Aug 2011), citing LBNL, 'Chiller Controls-related Energy Saving Opportunities' (Jan 2003); the LBNL 2003 report itself was not read. Full list: "Reference values" in `docs/validation.md`.
- **Constants:** CLAUDE.md rule 2 covers model constants; comparison targets stay in report scripts so the config SHA-256 in dataset metadata changes only when the model changes.
- **Not changed:** no equation, model code, config or MATLAB file (V6 unaffected). Tests added: the V12 closed form (`test_chiller.py`), and the half-space limit and golden values of the source average (`test_spreading_exact.py`).

## D25 — Day 8: operating dataset generation
- **Date:** 2026-12-14 (owner approved the plan; drafted with AI assistance)
- **Backend:** MATLAB generates the official dataset (SPEC §9), 8 processes, 1024-row chunks. `--backend python` is the fallback, chosen explicitly, never switched automatically; the sidecar records which ran.
- **No physics change.** MATLAB is slow mainly in the nested pump / flow-split root finding; changing it would mean re-running V6. Parallel processes are enough.
- **Sample:** one scrambled Sobol draw, N = 2^15, seed 20261214. Not V5/V6's seed, so V6's points are not the dataset's first rows. `v6_inputs` now calls the same sampler; its points are unchanged.
- **Failed and infeasible rows are kept.** `check_dataset` refuses a file whose inputs differ from the sample, whose solved rows have κ >= 1 (V13), that stores `C3` or `feasible`, or whose `feasible_ex_C3` disagrees with C1, C2, C4–C7.
- **The stored dataset does not depend on the W-class** (owner review, 2026-12-14). `C3` and `feasible` are not stored; `feasible_ex_C3` is (1 if none of C1, C2, C4–C7 is violated, 0 if any is, NaN if unknown; 0 for runaway and out_of_property_range rows). `dcct.data.io.feasible_for(df, w_class, cfg)` adds the class limit, and all later code (EDA, surrogate, annual, optimizer) must use it, never a stored class-dependent flag.
  - **Why:** C3 is a function of an input and a lookup. A stored W32 flag would label about 22 % of the dataset (feasible rows with 32 < T_fws_set ≤ 40 °C) infeasible for W40 work, and a classifier trained on it would mostly learn the C3 threshold instead of C1: in the 8192-row trial, 70 % of the W32-infeasible rows fail C3 only.
  - **Optimizer:** C3 is a box bound on the decision variable T_fws_set, not a surrogate target.
  - **SPEC §9 deviation:** `C3` and `feasible` are not stored; `feasible_ex_C3` is added. `solve_rack`, the batch API and MATLAB are unchanged (V6 unaffected).
  - **Sidecar:** `feasible_ex_C3_share` and `feasible_share_by_class` (W32, W40), as shares of all rows.
- **Column names** are the batch API's (`P_IT_W`, not SPEC's `P_IT`), plus `kappa_max`, `T_coil_out_C`, `s_fws` and others.
- **Provenance:** git commit, `git_dirty`, SHA-256 (CRLF read as LF) of both config files and both property tables, package versions. The full run happens after the code is committed: the generator refuses to write to `data/generated/` while `git_dirty` is true (trial runs use `--out-dir`). An existing version is never overwritten.
- **Measured timing** (this laptop, Core Ultra 7 155H, AC power; one clean run, no sleep):

  | Run | Rows | Solve time | Per solve |
  |---|---|---|---|
  | MATLAB, 1 process | 1024 | 566 s | 552 ms |
  | Python, 1 process | 1024 | 50 s | 49 ms |
  | MATLAB, 8 processes | 8192 | 1172 s wall | 143 ms per row overall (1123 ms inside each process) |
  | MATLAB, 8 processes (official v1) | 32 768 | 4707 s wall (1.31 h) | 144 ms per row overall (1129 ms inside each process) |

  An earlier attempt at the first three runs was about twice as slow (a leftover profiling process was running; cause not isolated), so treat the times as this machine's, not as a benchmark.
- **Trial results:** MATLAB and Python on the same 1024 rows of the new seed: 0 failures, worst scaled error 3.0e-12. 8-process and 1-process rows identical. 8192 rows: 8190 ok, 2 out_of_property_range, max κ 0.181. Feasible shares: without C3 86.0 %, W32 53.2 %, W40 74.8 % (first 1024 rows: 86.8 / 53.3 / 75.2 %).
- **Official dataset v1** (`data/generated/operating_v1.parquet`, 2026-12-14, commit `9ae3948`, clean tree, nothing changed during the run):
  - 32 768 rows: 32 754 ok, 14 out_of_property_range (kept). Modes: free 21 782, chiller 6102, partial 4870.
  - V13: κ < 1 on all 32 754 solved rows, max 0.184.
  - Feasible shares of all rows: without C3 85.9 %, W32 53.1 %, W40 74.7 %.
  - Python re-solve of 1024 random rows and of the 14 failed rows: 0 failures against MATLAB, worst scaled error 3.0e-12 (tolerance 1e-8). The stored file equals the raw MATLAB output exactly.

## D26 — Day 9: EDA notebook
- **Date:** 2026-12-14 (owner approved the plan and chose the tooling; drafted with AI assistance)
- **Tooling:** new `[notebook]` extra, `ipykernel` and `nbclient`. It is not part of `dev`, so CI installs are unchanged and CI does not execute notebooks (the dataset is not in the repo).
- **`notebooks/02_eda.ipynb` is committed with its outputs** (owner), so they are readable on GitHub. Conditions:
  - Outputs come from the official dataset. The first cell prints the file, version, git commit, `git_dirty` and the config and property hashes, and stops if the tree was dirty or a hash no longer matches.
  - Static matplotlib only (GitHub does not render interactive outputs), and under 2 MB.
  - The key figures are also saved as `reports/figures/eda_*.png`.
  - Class feasibility comes from `feasible_for`, W32 and W40 side by side.
  - `tests/test_notebooks.py` checks the committed file: executed once in order, no errors, static outputs, size, provenance, no user paths, no mis-decoded text.
- **Run with `PYTHONUTF8=1`:** `jupyter execute` (nbclient 0.11.0) opens the notebook with the locale encoding, which on Windows garbles `°C` in both cells and figures.
- **Findings** (dataset v1; assertions and tables are in the notebook):
  - Feasible: W32 53.1 %, W40 74.7 % of all rows; 93.8 % and 89.6 % of the rows the class limit allows.
  - C1 is the main constraint (sole violation on 3493 rows; C2 396, C5 309, C4 14). C6 and C7 are never violated.
  - All 14 `out_of_property_range` rows have 2 GPUs in series, s_tcs ≤ 0.354, u ≥ 0.847 and T_fws_set ≥ 39.3 °C.
  - **T_j_max does not depend on T_amb** (40 re-solves, largest change 1.5e-10 K): the FWS supply is held at its setpoint in every mode.
- **For Week 3** (facts, no model choice yet): the T_amb ≥ 35 °C split barely tests T_j_max (u > 0.9 does); `W_chiller_W` is zero on 66.5 % of solved rows and its positive values start at 0.57 W; 2.3 % of solved rows lie within ±1 K of the C1 limit; C6 and C7 need no classifier.
- **For Day 11:** T_amb is sampled to 45 °C; check the Phoenix weather against it.

## D27 — Day 10: global sensitivity (Sobol) and the register ranking
- **Date:** 2026-12-15 (owner approved the plan, set the ranges and reviewed the results; drafted with AI assistance)
- **Method (SPEC §9):** SALib Saltelli sampling, N_base = 1024, total and first order only, so 10 240 samples per operating point and 30 720 solves; seed 20261215; the same sample at every point; the eight parameters uniform and independent. Everything is in `config/sensitivity.json`, a separate file so the dataset's config hashes do not change. Python solver (V6: matches MATLAB to 1e-8). A sample without a solution stops the study; none occurred. SALib moved from `[ml]` to the core dependencies, so CI runs the tests.
- **Operating points**, all at u = 0.6 (inside the §12 inference profile) with the other inputs from `golden_rack_inputs`, one per cooling mode: chiller ("legacy") 18 °C facility water at 35 °C ambient; free cooling (W32) 30 °C at 15 °C; W40 warm water 38 °C at 35 °C. The W40 point is not purely partial: 95 of 10 240 samples (0.9 %) run chiller-only, because D22 takes the cheaper mode. Cooling power is continuous across that switch, so the indices stay valid.
- **Outputs:** T_j_max and P_total (register columns), plus P_cool, because P_total is mostly IT power and would hide the cooling parameters.
- **Ranges** (sources and status in `docs/assumptions.md`): R_jc, η_II, η_max and fan power proposed with AI assistance and accepted by the owner; f_leak 0.05–0.20 and β 0.01–0.03 set by the owner.
  - **Fan power 0.015–0.040: ASSUMED,** chosen around the SPEC default 2.5 % (not symmetric: midpoint 2.75 %). One vendor datasheet, for scale: Kelvion, 1.99 % of rated heat.
  - **η_II:** ASHRAE 90.1 Table 6.8.1-3, air-cooled chillers, Path A full-load EER ≥ 10.1 (as reproduced in Washington State WAC 51-11C-403323, Table C403.3.2(3)), at the AHRI 550/590 rating point of 44 °F (6.7 °C) leaving chilled water and 95 °F (35 °C) entering air (AHRI 550/590-2015 (I-P), Table 3, read via a third-party copy). COP = 10.1/3.412 = 2.96; with ΔT_e 5 K and ΔT_c 10 K the Carnot COP is 6.34, so η_II = 0.467. EER is total chiller package power including condenser fans (§C4.1.5.1, same copy), consistent with W_chiller being the whole package.
- **Runaway-free at the worst corner** (`tests/test_sensitivity.py`, not left to sampling): f_leak 0.20, β 0.03, R_jc 0.020, R''_TIM 0.10, approach 5 K, η_max 0.50 solves at all three points with κ = 0.212 / 0.341 / 0.514 and T_j = 62.2 / 78.2 / 92.0 °C. None of the 64 corners has a larger κ. The W40 corner is above T_j_lim = 90 °C (the sampled maximum there is 89.1 °C) and about 6 K of coolant inlet temperature from runaway. At higher load the ranges do run away (W32 at u = 0.9 from β ≈ 0.026), so these indices do not carry over to high load.
  - **C1 (T_j_max > 90 °C, margin 0) in the samples:** violated in 0 of 10 240 (0 %) at the W40 point, and at the other two. The W40 point is kept. The 92.0 °C corner shows the ranges do contain violations; the sample does not reach them.
  - T_j itself is **not** monotone in β: leakage is anchored at T_ref = 85 °C, so below 85 °C a higher β means less leakage (highest T_j at β = 0.01 for the first two points). The runaway margin is monotone while κ_ref = β·R·f_leak·TDP < 1 (here ≤ 0.42), which is why the test asserts on κ.
- **Results** (total-order S_T as chiller / free / W40; figure `reports/figures/sobol_total_order.png`, all values with 95 % intervals in `reports/sobol_indices.csv`):

  | Output | Standard deviation | Leading parameters |
  |---|---|---|
  | T_j_max | 4.3 / 4.5 / 4.7 K | R_jc 0.82 / 0.84 / 0.84, R''_TIM 0.12 at all three; nothing else above 0.04 |
  | P_total | 2.8 / 1.5 / 2.0 kW | chiller: η_II 0.52, β 0.39. free: β 0.58, R_jc 0.28, f_leak 0.20. W40: f_leak 0.40, R_jc 0.29, fan power 0.19, β 0.15 |
  | P_cool | 2.05 / 0.14 / 0.88 kW | chiller: η_II 0.97. free: η_max 0.91, fan power 0.09. W40: fan power 0.96 |

  - An index is a share of the variance, so read it with the standard deviation: η_max explains 91 % of P_cool in free cooling, but that is a spread of 0.14 kW.
  - T_j_max is almost additive (ΣS1 ≥ 0.99). P_total has interactions (ΣS_T up to 1.12 in free cooling, where S_T − S1 is largest for f_leak, 0.11, and β, 0.08); which pairs interact was not computed.
  - Pump η_max and CDU approach do not matter for T_j_max or P_total (S_T ≤ 0.03).
  - **Convergence:** S_T from the first 512 base points differs by at most 0.008; the largest 95 % half-width is 0.067, on indices of 0.58 and more. A rerun with the same seed gives a byte-identical CSV.
- **β default 0.012: low end of the range (measured ≈ 0.03), kept** (owner, after the indices). β is the slope of leakage through the anchor at T_ref = 85 °C. Below T_ref a larger β gives less leakage, so the default 0.012 overstates P_total for cool chips (conservative for energy); above T_ref and for the runaway margin it is non-conservative. At the three study points β = 0.03 would give P_total 6.2 / 4.3 / 3.4 kW and T_j 2.6 / 2.2 / 1.7 K below the default. The indices say β matters for P_total (0.39 / 0.58 / 0.15) and hardly for T_j_max (≤ 0.04). No default changed, so no result before D27 moves.
- **Left out of the study,** checked one at a time at the same three points:
  - `plate.d_port_m` 5–8 mm moves T_j by at most 0.15 K and P_total by at most 50 W.
  - `leakage.T_ref_C` 75–95 °C moves T_j by 1.3 / 1.5 / 1.7 K and P_total by 3.1 / 3.0 / 3.5 kW, comparable to f_leak over its range (1.2 / 2.7 / 4.1 kW). It stays out: for the leakage term a shift Δ of T_ref equals rescaling f_leak by e^(−βΔ), so the two are not separately identifiable. From the default f_leak 0.15 the range covers T_ref shifts of about −10 to +37 K at β = 0.03. The equivalence is not exact, because f_leak also scales dynamic power via (1 − f_leak), so **the P_total indices are valid for T_ref = 85 °C**.
- **Not done:** the `03_sensitivity` notebook listed in SPEC §14 (the script and figure cover §9); second-order indices.
- **Source limits:** AHRI 550/590 was read in its 2015 edition, via a third-party copy; the current 2023 edition was not read. ASHRAE 90.1 itself was not read.

## D28 — Day 11: weather inputs and workload profiles
- **Date:** 2026-12-18 (owner approved the plan, chose ERA5, the 15:00 peak with σ 0.03 and local standard time, and on review set the two humidity scenarios; drafted with AI assistance)
- **Scope:** inputs of the annual simulation only (SPEC §12). No policy, no annual run. Everything is in `config/annual.json`, a separate file so the dataset's config hashes do not change.
- **Weather:** Open-Meteo historical archive API with `models=era5` pinned (0.25° reanalysis, about 25 km), calendar year 2025 (the last full year; not a leap year, so 8760 h), hourly 2 m temperature and relative humidity, one request per site (Python standard library, no new dependency). The `best_match` default was not used because it blends models and can change. Requested coordinates snap to the 0.25° grid; the cells the API returned are Phoenix (33.5, −112.0, 335 m), Ashburn (39.0, −77.5, 92 m) and Dublin (53.25, −6.25, 11 m).
- **Time basis: local standard time, no DST.** `Etc/GMT+7` (Phoenix), `Etc/GMT+5` (Ashburn), `Etc/GMT` (Dublin); the Etc/GMT signs are inverted, so `Etc/GMT+7` is UTC−7. Every site then has exactly 8760 rows with no skipped or repeated hour. The inference peak at 15:00 is 15:00 standard time, which is 16:00 on the clock in summer at Ashburn and Dublin (Phoenix has no DST).
  - **Checked three ways:** `validate_weather` requires the API's UTC offset to equal the expected one and the hours to run from 2025-01-01 00:00 to 12-31 23:00 without gap, duplicate or reorder; `tests/test_annual_inputs.py` asserts that the first local row is 07:00 UTC (Phoenix), 05:00 (Ashburn) and 00:00 (Dublin) and that the wrong offset sign is rejected, and the slow test repeats this on the downloaded data; and a ±2 h lag test against airport stations (below) has its smallest error at lag 0 at all three sites.
- **Room humidity: two scenarios, both ASSUMED** (owner review, 2026-12-18). `RH_room` enters only C2 (`T_tcs_sup < T_dew + 2 K`), a closed-form check, so the physics runs need no clip and the dataset's RH range (0.20–0.70) does not apply to them. The room is assumed to keep the outdoor dew point (Magnus, the same constants and function as C2). `room_humidity` returns, per hour:
  - **uncontrolled (primary, conservative for condensation):** room dew point = outdoor dew point, no clip (`T_dew_C`). `RH_room_raw` is the relative humidity of air at 24 °C with that dew point; it exceeds 1 when the dew point is above 24 °C (2 h at Phoenix, 116 h at Ashburn, 0 at Dublin), and `solve_rack` rejects RH > 1, so C2 must be evaluated from `T_dew_C`, not from `RH_room_raw`.
  - **controlled:** RH_room capped at 0.70 (`RH_room_controlled`, valid `solve_rack` input, and the matching `T_dew_controlled_C`). The 0.20 floor is not applied.
  - Policies A and B (Days 12–13) report C2-violation hours under both scenarios.
- **Only high humidity matters for C2.** Checked with `solve_rack` (T_amb 25 °C, golden flows): C2 binds only if T_dew > T_tcs_sup − 2 K. At the lowest supply in the dataset (T_fws_set 15 °C + 3 K approach = 18 °C) that needs RH_room above 0.61 (T_dew 16 °C). Policy A (T_fws_set 18 °C) gives T_tcs_sup = 19.5 / 20.3 / 21.0 °C at u = 0.4 / 0.675 / 0.95, so it needs RH_room above 0.67 / 0.70 / 0.74. With the 0.70 cap (T_dew 18.2 °C) C2 can therefore bind only where T_tcs_sup is below 20.2 °C: policy A at low load (u below about 0.65 here). Policy B (T_fws_set 30 or 38 °C) has T_tcs_sup of 31.5–40.9 °C, would need a room dew point above 29.5 °C (the highest outdoor dew point of 2025 is 25.8 °C), and never binds. The low side (RH_room below 0.20: 2809 / 2653 / 101 h at Phoenix / Ashburn / Dublin) has no effect on any output or constraint.
- **Range report** (`python scripts/download_weather.py`; hours of 2025):

  | Site | T_amb min / mean / max [°C] | h < −10 °C | h > 45 °C | h > 35 °C | h RH_room > 0.70 (cap) | h room dew point > 24 °C | max dew point [°C] |
  |---|---|---|---|---|---|---|---|
  | Phoenix AZ | 0.5 / 24.5 / 47.7 | 0 | 38 | 1513 | 414 | 2 | 24.5 |
  | Ashburn VA | −13.2 / 14.1 / 37.2 | 32 | 0 | 21 | 1580 | 116 | 25.8 |
  | Dublin IE | −2.4 / 11.6 / 26.7 | 0 | 0 | 0 | 4 | 0 | 18.5 |

  - **Surrogate extrapolation in Week 4 is a T_amb question:** 38 h above 45 °C at Phoenix and 32 h below −10 °C at Ashburn. Physics-model runs (policies A and B) are not affected by the dataset range.
  - **Week 3 note (owner, 2026-12-18):** No surrogate input or target depends on RH_room. Feasibility is not learned as one composite label. C1 is the only learned feasibility target: T_j_max regression with the z·σ margin (SPEC §11), plus a C1 classifier because runaway rows have no T_j_max (**dropped 2026-12-20, D31**: no runaway can occur in the sampling box at the default leakage parameters). C2 is computed in closed form from the predicted T_tcs_sup and the hour's dew point (scenario-dependent, see Room humidity); C3 and C7 are bounds on inputs; C4, C5 and C6 are thresholds on the predicted T_tcs_ret, V_tcs_lpm and Re_max. The stored feasible_ex_C3 is kept as the ground-truth label for validating the combined prediction (false-safe rate), not as a training target.
  - Sanity: July mean T_amb is 35.9 °C at Phoenix, 26.9 °C at Ashburn and 17.3 °C at Dublin; January mean is 11.4, −0.6 and 5.7 °C.
- **Workload** (SPEC §12; `training` mean and σ from SPEC, the rest owner-approved): `training` u ~ N(0.9, 0.05) per hour, clipped to [0.1, 1.0] (the dataset's u range). `inference` u = 0.675 + 0.275·cos(2π(h − 15)/24) (0.4 to 0.95, peak 15:00, minimum 03:00) plus N(0, 0.03), clipped to [0.4, 0.95]. Seed 20261218; the two profiles use separate random streams (`default_rng([seed, index])`). The profile depends only on the hour of day, so the three climates get the same u series and differ only in weather.
- **Provenance** (as D25): CSVs in `data/weather/` (gitignored) with a sidecar per file: exact request URL, model, requested coordinates, the grid cell and elevation returned, UTC offset, download date (UTC) and the SHA-256 of the CSV. `load_weather` refuses a CSV whose hash differs from its sidecar. Downloaded 2026-12-17 21:33 UTC. The data is not in git, so a re-download is checked against the sidecar hash and will differ if the provider has revised the series.
- **ERA5 against airport stations** (one-off, not repo code; NOAA ISD hourly temperature and dew point from the NCEI Access Data Service for PHX 72278023183, IAD 72403093738, DUB 03969099999; the names and coordinates the service returned confirm the stations). Method: the observation nearest each UTC hour (within 30 min), ISD quality codes 0, 1, 4, 5, 9, compared with the ERA5 value of the same hour; the ERA5 dew point is the Magnus dew point of ERA5's own T and RH, the station's is its reported dew point (the formula behind it was not checked, so part of a difference may be formula).
  - **The station data covers 1 January to about 25 August 2025 only** (the service returned nothing later for all three stations; not investigated), so the figures below are for 64–65 % of the year, not annual values. ERA5 has 279 more hours above 35 °C at Phoenix after that window (1513 in the year against 1234 inside it).

  | Site (station) | Hours | Max ERA5 / station [°C] | Mean ERA5 / station [°C] | Temperature bias (ERA5 − station) | h > 35 °C ERA5 / station | Temperature RMSE |
  |---|---|---|---|---|---|---|
  | Phoenix (PHX) | 5667 | 47.7 / 47.8 | 25.46 / 26.35 | −0.90 K | 1234 / 1295 | 1.65 K |
  | Ashburn (IAD) | 5705 | 37.2 / 36.1 | 15.20 / 14.88 | +0.32 K | 21 / 8 | 1.21 K |
  | Dublin (DUB) | 5621 | 26.7 / 28.0 | 11.86 / 10.95 | +0.91 K | 0 / 0 | 1.52 K |

  | Site | Hours (dew point) | Dew point bias (ERA5 − station) | Dew point RMSE | Hours with station dew point > 16 °C | Bias / RMSE in those hours |
  |---|---|---|---|---|---|
  | Phoenix | 5665 | −0.94 K | 3.38 K | 259 | −0.05 K / 1.88 K |
  | Ashburn | 5706 | +0.34 K | 1.21 K | 2010 | +0.14 K / 0.90 K |
  | Dublin | 5621 | +1.25 K | 1.65 K | 114 | +0.44 K / 0.77 K |

  - **Dew point matters for C2 only above about 16 °C.** At Ashburn, where those hours are common (2010 of 5706), ERA5 is within 0.14 K of the station on average (RMSE 0.90 K). Phoenix's large RMSE (3.38 K) comes with a mean dew point of 1–2 °C (station 2.1, ERA5 1.2), far below anything C2 can bind at. Dublin: ERA5 has 295 hours above 16 °C against 114 at the airport on the same hours, and its cell is 19 km from the airport.
  - Phoenix: ERA5 is cooler by 0.9 K on average and has 5 % fewer hours above 35 °C than the airport; the hot tail is slightly under-represented, so Phoenix cooling energy is likely a little optimistic (quantified on Days 12–13, below). The annual maximum agrees to 0.1 K. **The Phoenix mean bias may partly reflect the airport's urban heat island (cause not verified).**
  - Dublin: the ERA5 cell is about 19 km south of the airport and 63 m lower (11 m against 73.8 m), so part of its +0.9 K temperature bias is location, not reanalysis error. The requested city-centre coordinates are kept.
  - Ashburn: ERA5 is 1.1 K above Dulles at the maximum.
  - **Lag test (temperature):** RMSE is smallest at lag 0 at all three sites (Phoenix 1.65 K against 1.88 / 2.23 K at −1 / +1 h; Ashburn 1.21 against 1.52 / 1.59; Dublin 1.52 against 1.74 / 1.60).
- **Days 12–13 (owner, 2026-12-18):** besides policies A and B on the 2025 ERA5 year under both humidity scenarios, run Phoenix A and B again with T_amb + 0.9 K (the mean ERA5 cold bias against PHX in the comparison window) and report the change in annual cooling energy, so the cold bias is quantified.
- **Source limits:** the ISD service documentation was not read (endpoint and station IDs were confirmed only by the names the service returned); ERA5 and ISD papers were checked in OpenAlex but not read; the Open-Meteo citation format comes from a web search result of its licence page, which was not opened (README Sources).

## D29 — Day 12: annual simulation of policies A and B
- **Date:** 2026-12-18 (owner approved the plan and chose the fixed pump speed, the Python backend with a MATLAB spot check, the one-week gate and five additions) and 2026-12-19 (owner reviewed the first table, ordered the leakage sensitivity and decided on β) and 2026-12-19, Day 13 (owner chose the figure content, the H1 report and the SPEC §10 change); drafted with AI assistance
- **Scope:** SPEC §12 / P7. The baseline annual table that policy C is compared against in Week 4: policies A (Legacy, T_fws_set 18 °C) and B (Warm-water, W-class limit − 2 K) with `solve_rack` over the 2025 ERA5 year at Phoenix, Ashburn and Dublin, both workloads, both humidity scenarios. Results: `reports/annual_v1.md` and `.csv` (24 rows: policy A is one run and appears under both W-classes; the markdown shows it once, the CSV marks the copy `repeat`), `reports/annual_bias_phoenix_v1.csv`, `reports/annual_leakage_sensitivity_v1.csv`. Hourly data: `data/generated/annual_v1.parquet` (gitignored) with its sidecar. All figures are model estimates under the stated assumptions, not real-world savings.
- **Design (owner):**
  - **Fixed pump speed** s_tcs = 0.76 for every policy and hour (the golden-rack speed, 180 L/min at 40 °C). The flow drifts with fluid temperature: V_tcs is 173.4 L/min (A) to 181.0 L/min (B_W40), −3.7 % to +0.6 % around 180, and the table reports its mean, minimum and maximum.
  - **Three set points are solved:** A 18 °C, B_W32 30 °C, B_W40 38 °C. 18 runs of 8760 h (157 680 solves) plus the Phoenix run with T_amb + 0.9 K (6 runs, 52 560 solves; D28); dew point and humidity are not shifted.
  - **Humidity without extra solves.** `RH_room` enters only C2, so each hour is solved once with `RH_room_controlled`. C2 (controlled) is the solver's flag; C2 (uncontrolled) is the closed form T_tcs_sup < T_dew + 2 K (a test checks that the closed form reproduces the solver's C2 exactly in the controlled scenario).
  - **No silent drops.** A failed hour (runaway, out_of_property_range, not_converged) stops the run (`check_complete`); no total is formed. The official run had 0 failed hours in all runs, 8760 h each.
  - **Constraint hours are reported per run,** C1 to C7, with C2 in both scenarios and C3 for the row's W-class. C1 hours in B_W40 training are a result: SPEC's zero-violation rule applies to policy C only.
- **Checks:**
  - **Gate** (before the full runs): one 168 h week per site, all set points and both workloads, solved row by row: every row `ok`, V5 residual below 1e-6·P_IT, κ_max < 1, P_total = P_IT + P_cool to 1e-14. Weeks: Phoenix 2025-08-02 (hottest), Ashburn 2025-07-11 (highest dew point), Dublin 2025-01-03 (coldest). 3024 solves.
  - **Run:** 210 240 solves in 1474 s (Python, 8 processes) on a clean tree at commit `8d07fda`.
  - **MATLAB spot check:** 1024 hours stratified over site × set point × workload (seed 20261219): worst scaled error 2.83e-12 against the 1e-8 tolerance of V6 and D25; status, mode and every constraint flag identical. This is a sample, not a re-solve of every hour. The table was marked provisional until it passed.
- **Annual energy, total E_IT + E_cool [MWh]:**

  | | A | B_W32 | B_W40 |
  |---|---|---|---|
  | Phoenix training | 1077 | 1017 | 998.3 |
  | Phoenix inference | 855.3 | 807.6 | 790.6 |
  | Ashburn training | 1011 | 979.0 | 981.8 |
  | Ashburn inference | 800.9 | 773.1 | 776.0 |
  | Dublin training | 978.1 | 968.5 | 979.5 |
  | Dublin inference | 770.9 | 764.1 | 774.1 |

- **Findings** (numbers in `reports/annual_v1.md`, computed from the results):
  - **Leakage (H2).** IT energy is higher at warmer set points and the same at every site: A to B_W32 +16.8 MWh training (+1.8 %), +14.8 inference (+2.0 %); A to B_W40 +29.7 (+3.2 %) and +26.2 (+3.6 %); the step W32 to W40 alone is +12.9 and +11.4 MWh.
  - **W32 against W40 depends on the climate (H2, interior optimum).** Training, W40 against W32: Dublin +11.1 MWh (+1.1 %), Ashburn +2.8 (+0.3 %), Phoenix −18.6 (−1.8 %). The cooling energy W40 saves is 1.9 / 10.2 / 31.5 MWh (Dublin / Ashburn / Phoenix) against 12.9 MWh of added leakage. At Dublin B_W32 already free-cools 8723 of 8760 h and uses 13.6 MWh of cooling, so there is almost nothing left to save.
  - **pPUE alone picks the wrong set point** in 4 of 6 cases (both workloads at Dublin and Ashburn). Dublin training: W40 has the better pPUE (1.012 against 1.014) but uses 11.1 MWh more, because the added leakage sits in the IT denominator.
  - **T_j,max and E_IT do not depend on the site.** The plant holds T_fws_sup at the set point (CDU bypass and chiller trim, D20), so the weather reaches the cooling power but not the chips. The 370 C1 hours of B_W40 training (4.2 %, T_j,max 90.68 °C) are the same at every site: exactly the hours with u ≥ 0.986, a load effect.
  - **C2 binds only in policy A. Controlled scenario: only at low load. Uncontrolled: at all loads.** Controlled: Ashburn inference 823 h (training 0), Phoenix inference 288 h, Dublin 1 h; mean load in those hours u = 0.49 against 0.68. At low load the CDU approach T_tcs_sup − T_fws_set shrinks (1.6 K at u ≤ 0.5, 3.0 K at u > 0.9), so T_tcs_sup falls toward the dew point + 2 K. Uncontrolled the room dew point is not capped: up to 1579 h (Ashburn inference; Ashburn training 1381 h), spread over all loads. Policy B has none in either scenario, and C3 is 0 in every row.
  - **Phoenix cold bias (+0.9 K).** Annual cooling energy rises 4.5 to 8.6 %. The saving A − B_W32 changes by only 2 to 3 % in cooling energy (training 77.1 to 79.1 MWh) and 3 % in total energy (60.3 to 62.3 MWh); no ranking of the three set points changes, in either workload.
- **Leakage sensitivity of the W32 against W40 ranking** (owner review). B_W32 and B_W40, training workload, all three sites, one parameter at a time moved to the bottom and the top of its D27 range (`config/annual_sensitivity.json`), every other parameter at its default. W40 minus W32 in total energy [MWh]; a negative value means W40 uses less:

  | Site | default (β 0.012, f_leak 0.15) | β = 0.01 | β = 0.03 | f_leak = 0.05 | f_leak = 0.20 |
  |---|---|---|---|---|---|
  | Dublin | +11.1 (+1.1 %) | +8.8 (+0.9 %) | +33.0 (+3.5 %) | +2.1 (+0.2 %) | +16.0 (+1.7 %) |
  | Ashburn | +2.8 (+0.3 %) | +0.5 (+0.05 %) | +24.9 (+2.6 %) | **−6.2 (−0.6 %)** | +7.7 (+0.8 %) |
  | Phoenix | −18.6 (−1.8 %) | −20.9 (−2.1 %) | **+4.1 (+0.4 %)** | −27.6 (−2.7 %) | −13.6 (−1.3 %) |

  - **What moves:** the cooling energy W40 saves hardly changes between variants (Dublin 1.7 to 1.9, Ashburn 9.9 to 10.2, Phoenix 30.6 to 31.7 MWh); the leakage it adds does: +4.0 / +12.9 / +17.9 MWh at f_leak 0.05 / 0.15 / 0.20 (about proportional to f_leak, as expected) and +10.7 / +12.9 / +34.8 MWh at β 0.01 / 0.012 / 0.03.
  - **Conclusion.** Dublin: B_W32 in every variant (the smallest margin is +2.1 MWh, +0.2 %, at f_leak = 0.05). Phoenix: B_W40 in four variants, B_W32 at β = 0.03. Ashburn: B_W32 in four variants, B_W40 at f_leak = 0.05, and +0.5 MWh at β = 0.01. So the choice between W32 and W40 at Phoenix and Ashburn depends on leakage parameters that are not measured for this GPU class; only Dublin is settled within the range tested.
  - **C1 at B_W40 grows with leakage:** 273 h at f_leak = 0.05 (T_j,max 90.31 °C), 340 at β = 0.01, 370 at the defaults (90.68 °C), 447 at f_leak = 0.20, 711 at β = 0.03 (91.91 °C). The B_W32 runs have no C1 hour.
- **β default stays 0.012** (owner, 2026-12-19). It is not changed because (a) the reason to change it appeared together with the Phoenix result, and CLAUDE.md rule 3 forbids tuning after seeing results; (b) neither value is well grounded for a 2025 GPU: 0.012 is ASSUMED, and about 0.03 comes from two older 28 nm parts (Price et al. K20 fit and De Vogeleer et al., as recorded in `docs/assumptions.md` and D27); (c) changing it would invalidate dataset v1, D27, the EDA and these runs. β is reported as the key open uncertainty of the W32-against-W40 choice instead.
- **H1 (chiller hours), added Day 13** (`reports/annual_v1.md` section 7, from the stored results; chiller hours are hours not in free-cooling mode). SPEC's H1 reads "warm-water operation (W32/W40) removes most chiller hours in Dublin and Ashburn"; "most" is read as more than half of policy A's chiller hours removed. **It holds in 8 of 8 cases.** Training, chiller hours A / B_W32 / B_W40: Dublin 4283 / 37 / 0, Ashburn 5203 / 1812 / 186, Phoenix 7771 / 4618 / 2421 (Phoenix is not part of H1; W32 removes 41 % of its hours, W40 69 %). Chiller energy, training [MWh]: Dublin 10.89 / 0.02 / 0.00, Ashburn 47.60 / 4.32 / 0.15, Phoenix 116.08 / 37.34 / 9.11. Inference gives the same pattern (Dublin 3479 / 32 / 0, Ashburn 4882 / 1469 / 175 h). The chiller energy falls faster than the hours (Ashburn W32: −65 % hours, −91 % energy) because the hours that remain are the mild ones with a small lift.
- **Monthly energy figure, added Day 13** (`reports/figures/annual_monthly_energy_v1.png`, `src/dcct/annual/report.py`; regenerated by `scripts/run_annual.py --version 1 --reports`). **Deviation from SPEC P7 (owner decision, 2026-12-19):** P7 asks for a monthly stacked-energy figure per climate. Full IT energy is 57 to 82 MWh a month against 0.9 to 19.7 MWh of cooling, so a full stack would hide the differences between policies. The figure stacks the cooling energy (pumps, fans, chiller) and the IT energy added above policy A's in the same month (leakage); A's added leakage is 0 by definition, and the caption says so. A bar's height is therefore the monthly total energy minus policy A's IT energy, and the difference between two bars is the difference in total energy (W40 minus W32 stays between −4.6 and +1.1 MWh in every month and case). All six panels share one y-axis. Check: the yearly sum of each of the 18 stacks equals E_cool + (E_IT − E_IT of A) in `annual_v1.csv` to 1e-13 MWh. The figure carries the model-estimated caption and names the three bars (A · W32 · W40) under each panel's first month. The orange, aqua and yellow fills are below 3:1 contrast on white, so the legend and a table view carry the identity of the parts: `reports/annual_monthly_v1.csv` (216 rows: site, workload, policy, month and the four parts in MWh, written by `report.py` from the same data as the figure and named in the caption; owner decision, 2026-12-19).
- **Provenance** (as D25): the sidecar records the run's git commit and `git_dirty` (clean), the config and property-table hashes, the SHA-256 of `config/annual.json` (`a0bb56d5…`, identical byte for byte to the committed file) and of each site's weather CSV, the workload seed, the gate weeks, the status counts per run, wall time, backend and workers, and the spot check. The leakage sensitivity has its own entry: commit `9a92e92`, `git_dirty` false, SHA-256 of `config/annual_sensitivity.json`, 1337 s on 8 processes; its inputs are the stored hours of the main run. The sensitivity config is a separate file so that `config/annual.json` keeps the content its run recorded.
- **Limits:** one weather year (2025), ERA5 (D28 gives the bias against airport stations), a fixed pump speed, steady-state hours with no transients, and one leakage model. The Phoenix bias run shifts temperature only. Costs use one price at every site. The sensitivity moves one leakage parameter at a time and covers the training workload only.
- **Not changed:** the solver, its tolerances and every default. New constants are in `config/annual.json`, `config/annual_sensitivity.json` and `docs/assumptions.md`.

## D30 — Day 13: dew-point margin dropped from the surrogate features
- **Date:** 2026-12-19 (owner decision)
- **Decision:** SPEC §10 listed a "dew-point margin" among the engineered physics features. It is dropped.
- **Reason:** D28 keeps `RH_room` out of the surrogate inputs: room humidity enters only constraint C2, and is not a state of the operating dataset. Without it a dew-point margin cannot be built from the surrogate's inputs. C2 is instead decided in closed form from the predicted `T_tcs_sup` and the hour's dew point, T_tcs_sup < T_dew + 2 K (the form D29 tests against the solver's flag), so a learned feature would add nothing.
- **Changed:** the local `SPEC.md` §10 feature list (marked "dropped, D30"). The other engineered features (ṁc_p of the TCS, the caloric rise estimate, T_fws_set − T_amb, the Re estimate) stay.
- **Not changed:** the `constraints.dew_margin_K` constant (2 K, `docs/assumptions.md`), which C2 still uses; no equation, model code, config or dataset.

## D31 — Day 14: surrogate splits, metrics and baselines
- **Date:** 2026-12-20 (owner decided the C1 metric, the closed-form pump power, the validation rule and the dependency; drafted with AI assistance)
- **Scope:** SPEC §10 / P8, first step (SPEC's "Day 15"): the four splits, the metrics and the two baselines, 0-D physics and ridge on 2nd-order polynomials. No model of the later steps (GBM, hurdle, MLP, UQ). No physics, solver, dataset or default changed. Code in `src/dcct/surrogate/`, `scripts/run_surrogate.py`; constants in `config/surrogate.json` (separate file, so the dataset's config hashes do not change).
- **Owner decisions:**
  - **C1 false-safe rate** = false-safe rows / rows predicted safe, on the optimizer's rule T̂_j + z·σ̂ ≤ 90 °C with z = 1.645 (SPEC §11.1). Acceptance ≤ 0.5 % on the whole test set. It is also reported for the boundary band (true T_j_max within ±2 K of 90 °C), which has no threshold yet and is the value to discuss: it informs z in Week 4. The other two definitions (share of all rows, share of truly unsafe rows) are reported too. There is no C1 classifier (decision 2026-12-20 below). Every false-safe figure is labelled "constant σ̂ (validation RMSE)" until Day 18 replaces σ̂ with a per-point uncertainty. Physics re-verification of every optimizer choice (SPEC §11) stays the final safety net.
  - **`W_pump_fws` is closed form, not learned.** W = W_ref·V_fws_frac³ with W_ref = 150 kPa × 2.5 L/s ÷ (0.65 × 0.80) = 721.1538 W (`dcct.surrogate.models.w_pump_fws_W`, from `fws_operating_point`). The closed-form speed keeps V/s, hence η_pump, constant, and Δp ∝ V². Max relative error against the 32 754 solved rows of dataset v1: 8.9e-16. `tests/test_surrogate.py` asserts the law against fresh `solve_rack` and `fws_operating_point` results (default suite, so also CI, so a changed FWS model breaks it) and against the dataset (skipped where the dataset is absent).
  - **Extrapolation splits validate on an edge band**, so model selection sees extrapolation without touching the test set (rule 8); each model is refit on train + validation after tuning.
  - **The extrapolation splits are stress tests only. The model deployed in Week 4 is trained on the full u and T_amb ranges** (about half the hours of the training workload have u > 0.9, and the annual weather reaches outside the dataset's T_amb range for 38 h above 45 °C at Phoenix and 32 h below −10 °C at Ashburn, D28).
  - **scikit-learn is a core dependency** (`>=1.9,<1.10`, as SALib in D27), so CI runs the tests. **Every saved model has a JSON sidecar with the scikit-learn, numpy, scipy, pandas, joblib and Python versions**, and `load_model` refuses a different scikit-learn version (joblib files are version-specific, and the Week 4 app must load them). xgboost, torch and shap wait for their days.
- **Splits** (`config/surrogate.json`, seed 20261220; rows are all 32 768, regressors use the 32 754 solved rows):

  | Split | Train | Validation | Test | Rows train / val / test |
  |---|---|---|---|---|
  | random | 70 % | 15 % | 15 % | 22 938 / 4 915 / 4 915 |
  | extrap_T_amb | T_amb < 29 °C | 29 ≤ T_amb < 35 °C | T_amb ≥ 35 °C | 23 235 / 3 575 / 5 958 |
  | extrap_u | u ≤ 0.8 | 0.8 < u ≤ 0.9 | u > 0.9 | 25 486 / 3 641 / 3 641 |
  | topology | 85 % of 1 GPU in series | the other 15 % (no edge exists) | 2 GPUs in series | 13 926 / 2 458 / 16 384 |

  The 14 failed rows (all 2 GPUs in series, u ≥ 0.847, D26) have no outputs and no known C1; they sit in the test sets (4, 2, 10 and 14 of them) and the C1 rate leaves them out, reporting the count.
- **Features** (inputs and config only, never an output, never `RH_room`): the eight inputs, plus ṁc_p of the TCS and the caloric rise Q_design·u/(ṁc_p) (properties at T_fws_set + CDU approach, flow = s_tcs × the 240 L/min full-speed design flow), T_fws_set − T_amb, and a channel Reynolds number at an even split over the tray's branches. **Targets learned (9):** T_j_max, T_tcs_sup, T_tcs_ret, P_IT, W_pump_tcs, W_fan, W_chiller, V_tcs and Re_max (the last two for the C5 and C6 thresholds, D28). P_total is the sum of its parts. `mode` and the hurdle model are Day 16.
- **Baselines:** (1) **0-D physics:** T_j = T_fws_set + approach + u·TDP·R_total(design flow 2 L/min per plate, the row's R''_TIM); T_tcs_sup = T_fws_set + approach; P_IT = u × chip heat + Q_other; T_tcs_ret = T_tcs_sup + P_IT/(ṁc_p estimate). No leakage coupling, no topology. It gives no estimate for the other targets. (2) **Ridge:** scale, degree-2 polynomial, scale, `Ridge`; alpha per target from a grid on the validation rows only. σ̂ is one constant per model and split: the validation RMSE of T_j_max before the refit.
- **Results** (`reports/surrogate_metrics_v1.csv`, `reports/figures/surrogate_parity_baselines.png`; model-estimated; test rows only; false-safe rates are of predicted-safe rows, as count of count):

  | Split | Model | T_j MAE / P99 / max [K] | σ̂ [K] (constant, validation RMSE) | False-safe, whole test set (constant σ̂ (validation RMSE)) | False-safe, ±2 K band (constant σ̂ (validation RMSE)) |
  |---|---|---|---|---|---|
  | random | 0-D | 5.49 / 19.79 / 27.58 | 7.09 | 1.35 % (55 of 4061) | 49.1 % (26 of 53) |
  | random | ridge | 0.39 / 1.73 / 4.65 | 0.52 | **0.14 % (6 of 4274)** | 9.8 % (6 of 61) |
  | extrap_T_amb | 0-D | 5.50 / 19.68 / 28.26 | 7.02 | 1.34 % (66 of 4933) | 34.3 % (25 of 73) |
  | extrap_T_amb | ridge | 0.39 / 1.78 / 4.02 | 0.53 | 0.10 % (5 of 5192) | 6.0 % (5 of 84) |
  | extrap_u | 0-D | 7.89 / 24.03 / 28.26 | 9.09 | 5.20 % (46 of 885) | 43.6 % (17 of 39) |
  | extrap_u | ridge | 0.63 / 3.19 / 4.99 | 0.77 | 0.67 % (11 of 1634) | 13.1 % (11 of 84) |
  | topology | 0-D | 6.79 / 21.38 / 28.26 | 5.55 | 3.87 % (548 of 14159) | 46.3 % (196 of 423) |
  | topology | ridge | 1.77 / 6.91 / 9.45 | 0.53 | 1.94 % (276 of 14195) | 39.0 % (176 of 451) |

  - **Ridge, random split, against the SPEC §10 targets:** T_j MAE 0.39 K (target ≤ 0.3), P99 1.73 K (≤ 1.0), P_total MAPE 1.78 % (≤ 1 %), W_chiller MAPE on positive rows 183 % (≤ 5 %; WAPE 53 %). Only the false-safe rate meets its target (0.14 % against 0.5 %). These are baselines, the bar for Days 16–18, not candidates.
  - **The whole-set rate flatters; the band does not.** At the 90 °C limit the ridge's miss rate among predicted-safe rows is 9.8 % (6 of 61), against 0.14 % over the whole set, because most rows are far from the limit. The other two definitions on the random split: 0.12 % of all rows and 1.01 % of truly unsafe rows (6 of 596). With 61 band rows the band rate is coarse.
  - **u > 0.9 is the hardest stress test for safety:** 51 % of its solved rows violate C1 (7 % at u ≤ 0.9), and the ridge's whole-set rate rises to 0.67 % (above 0.5 %) and its band rate to 13.1 %. T_amb ≥ 35 °C barely matters (T_j does not depend on T_amb, D26).
  - **Topology** is the expected failure: P_total MAPE 23 %, T_j MAE 1.77 K, band rate 39 %. The 0-D estimate ignores the topology by construction.
  - **0-D physics** has no skill near the limit: its 5–8 K errors leave 34–49 % of band rows called safe. Its P_IT MAE is 4.07 kW against the ridge's 0.09 kW, because it has no leakage.
- **Open for Day 16 and later:**
  - **Dataset v1 has no runaway row, and none can occur in its input box** (decision 2026-12-20, below). The C1 classifier is dropped.
  - **σ̂ here is one constant per split.** Day 18 replaces it with a per-point uncertainty (ensemble, quantile GBM); then the band rate decides z.
  - **One seed, one dataset.** No spread over seeds was computed.
- **Owner decisions of 2026-12-20, after the baselines:**
  - **No C1 classifier.** Runaway cannot occur in dataset v1's input domain at the default leakage parameters (β 0.012 K⁻¹, f_leak 0.15, T_ref 85 °C). At the worst corner of the sampling box (u 1, T_fws_set 45 °C, R''_TIM 0.10 K·cm²/W, φ_UA 0.70, V_fws_frac 0.40, 1 and 2 GPUs in series, s_tcs 0.3–1.0) the largest κ that solves is 0.178 (T_j_max 125.6–129.3 °C); at low s_tcs the model reaches `PropertyRangeError` (coolant above 80 °C) first. κ and the outcome do not depend on T_amb (identical at −10 and 45 °C). `test_runaway_cannot_occur_in_the_sampling_box_at_the_default_leakage_parameters` reproduces this (16 corners, 10 solve; asserts κ < 0.5 and never `ThermalRunawayError`). **C1 = the regression T̂_j + z·σ̂ ≤ 90 °C only.** The classifiers still to come in Week 3 are the W_chiller hurdle (P(chiller on)) and the `mode` classifier (SPEC §10). Supersedes the "plus a C1 classifier" clause of the D28 Week 3 note.
  - **The 14 `out_of_property_range` rows** are excluded from regression training (no outputs) and kept as infeasible ground truth: coolant above 80 °C implies T_tcs_ret > 65 °C, so C4 is violated by construction (stored C4 = 1 on all 14). `failed_rows_c4` applies the C4 rule to the predicted T_tcs_ret on them, and each row not flagged is reported as a false-safe row (`C4_failed_rows` in the metrics CSV and the script output). Result: **all of them are flagged, 0 false-safe**, for both models on every split's test rows (4, 2, 10 and 14 rows). Predicted T_tcs_ret on the 14 rows: ridge 69.0–75.4 °C (the four refits), 0-D 66.7–71.2 °C, against 65 °C; the 0-D margin is only 1.7 K. `test_the_c4_rule_flags_every_out_of_property_range_row_of_the_dataset` asserts it for the random-split ridge.
  - **Label.** Until Day 18 every false-safe figure (CSV `note` column, table headers, figure legend and panels, console output) says "constant σ̂ (validation RMSE)".
- **For later steps (owner, 2026-12-20):**
  - **MODEL_CARD.md** (when written): the surrogate is valid only at the default leakage parameters (β 0.012, f_leak 0.15, T_ref 85 °C). Runaway is possible at β = 0.03 (D27, Day 10), which is outside its validity.
  - **Week 4:** the app installs exact pins (`==`) generated from the deployed model's sidecar (for example `requirements-app.txt`), not the `>=1.9,<1.10` range.
  - **`pytest -m slow` once before the Week 3 sign-off** (not run for Day 14; the code it covers is unchanged).
- **SPEC §10 deviations (local `SPEC.md` mirrored):** false-safe definition made exact; no C1 classifier; `W_pump_fws` closed form; validation bands for the extrapolation splits; WAPE added next to the W_chiller MAPE.
- **Model file:** `data/generated/surrogate_ridge_random_v1.joblib` and `.json` (gitignored) is the random-split ridge, scikit-learn 1.9.1, saved to prove the round trip; it is a baseline, not the Week 4 model. The range `>=1.9,<1.10` still allows other patch versions, so the app's environment must use the exact version in the deployed model's sidecar.
- **Not changed:** the solver, its tolerances, MATLAB, `docs/physics.md`, every default, dataset v1.

## D32 — Day 15: gradient boosting, mode classifier and chiller hurdle
- **Date:** 2026-12-22 (owner decided the library, the feature sets, the hurdle gate, the two chiller variants and the reporting; drafted with AI assistance)
- **Scope:** SPEC §10 model 2 (SPEC's "Day 16") and the hurdle, on the four splits and metrics of D31. No final model is chosen (SPEC Day 20–21). No physics, solver, dataset or dependency change; no GBM model file is saved. Code in `src/dcct/surrogate/gbm.py`, `scripts/run_surrogate_gbm.py`; constants in `config/surrogate.json`.
- **Owner decisions:**
  - **scikit-learn `HistGradientBoosting`, not XGBoost/LightGBM** (SPEC §10 deviation): monotone constraints and quantile loss with no new dependency.
  - **T_j_max on seven raw inputs** (T_amb dropped, D26), monotone in +u, +T_fws_set, +R''_TIM, −V_fws_frac; s_tcs free (D23). No engineered features: they move with the raw inputs and would break the guarantee. The same model without constraints is reported as the cost of the constraint method; the physics itself is monotone.
  - **One three-class `mode` model on all 12 features;** P(chiller on) = 1 − P(free) is the hurdle gate, so mode and chiller power cannot contradict each other (`mode == free` ⇔ `W_chiller = 0` on all 32 754 solved rows).
  - **Two chiller variants, chosen on validation:** `log` (SPEC's form: one regressor on log W over chiller-on rows, W = P(on)·exp(ŷ)) and `per_mode` (regressors for `partial` and `chiller` on the trim duty Q = W·COP, clipped at ≥ 0; W = (P_partial·Q_partial + P_chiller·Q_chiller)/COP, COP closed form from `physics.chiller`).
  - **Expected value and hard gate are both reported;** the model returns the expected value. Tree outputs are piecewise constant, so neither is smooth (SLSQP uses the MLP gradients, SPEC §11.1). exp(ŷ) is not bias-corrected.
  - **The W_chiller MAPE ≤ 5 % target is unchanged.** WAPE and the MAPE on rows above 200 W are reported beside it.
- **Fitting:** learning rate 0.1; 15 or 31 leaves and the tree count chosen per estimator on the validation rows (early stopping, patience 30), then refit on train + validation. The tree count is the early-stopping count, which includes the 30 rounds without improvement. σ̂ = validation RMSE of T_j_max before the refit, constant per split. No further tuning.
- **Validation (random split, fitted on train only; `reports/surrogate_gbm_validation_v1.csv`, byte-identical on a repeat run):** T_j MAE / P99 0.73 / 2.81 K monotone, 0.32 / 1.21 K unconstrained. Chiller WAPE: `log` 4.69 %, `per_mode` 1.42 % → **`per_mode`**. Hard gates: 4.68 % and 1.24 %. On/off accuracy 99.59 %, three-class 99.08 %. Chiller-on rows below 200 W: 2.20 % of 9 305 rows, 0.023 % of their energy (train + validation).
- **Test rows were scored once,** after a review of the diff found no leakage and one crash (`σ̂` cannot be printed in cp1252 when output is piped), fixed before the run.
- **Random split against the SPEC §10 targets** (model-estimated; test rows; `reports/surrogate_gbm_test_v1.csv`):

  | Quantity | Target | Monotone GBM | Result | Unconstrained GBM | Ridge (D31) |
  |---|---|---|---|---|---|
  | T_j MAE | ≤ 0.3 K | 0.72 K | **fail** | 0.3001 K (fail) | 0.39 K |
  | T_j P99 | ≤ 1.0 K | 2.59 K | **fail** | 1.19 K (fail) | 1.73 K |
  | T_j max | report | 3.86 K | – | 2.25 K | 4.65 K |
  | P_total MAPE | ≤ 1 % | 0.22 % | pass | – | 1.78 % |
  | W_chiller MAPE, chiller on | ≤ 5 % | 4.59 % | met on the random test split, not robust | – | 183 % |
  | On/off accuracy | ≥ 99 % | 99.80 % | pass | – | – |
  | False-safe, whole test set, constant σ̂ (validation RMSE) | ≤ 0.5 % | 0.07 % (3 of 4237) | pass | 0.05 % (2 of 4288) | 0.14 % |
  | False-safe, ±2 K band, constant σ̂ (validation RMSE) | no threshold | 8.3 % (3 of 36) | – | 2.7 % (2 of 75) | 9.8 % |

- **All splits, monotone T_j model with the `per_mode` chiller** (false-safe with constant σ̂ (validation RMSE)):

  | Split | T_j MAE / P99 [K] | False-safe whole / band | P_total MAPE | Chiller WAPE | Chiller MAPE: all on / above 200 W | On/off / 3-class |
  |---|---|---|---|---|---|---|
  | random | 0.72 / 2.59 | 0.07 % / 8.3 % | 0.22 % | 1.62 % | 4.6 % / 3.2 % | 99.80 / 99.23 % |
  | extrap_T_amb | 0.69 / 2.51 | 0.02 % / 2.1 % | 0.32 % | 1.91 % | 5.2 % / 3.1 % | 99.48 / 97.45 % |
  | extrap_u | 3.10 / 7.82 | 0.88 % / 22.0 % | 4.61 % | 4.93 % | 11.1 % / 6.9 % | 98.93 / 97.41 % |
  | topology | 2.75 / 9.07 | 3.58 % / 43.7 % | 0.29 % | 2.10 % | 7.9 % / 4.2 % | 99.60 / 98.81 % |

- **`log` against `per_mode` on the test rows**, expected values, as WAPE / MAPE on chiller-on rows: random 4.8 / 8.2 % against 1.6 / 4.6 %; extrap_T_amb 9.3 / 11.1 against 1.9 / 5.2 %; extrap_u 7.9 / 14.0 against 4.9 / 11.1 %; topology 6.2 / 11.8 against 2.1 / 7.9 %. The hard gate of `per_mode` has a lower WAPE than the expected value on the random split (1.43 against 1.62 %), but it is worse on random-split MAPE (4.67 against 4.59 %) and on both WAPE (5.17 against 4.93 %) and MAPE (13.3 against 11.1 %) for extrap_u. The expected value stays.
- **Read with care:**
  - **The chiller 5 % target is met on the random test split, not robust:** 4.59 % on one seed, the train-only model had 5.8 % on validation, and the extrapolation and topology splits miss it. A 5-fold check of `per_mode` on the random split's train + validation rows (`scripts/run_surrogate_gbm.py --folds`, no test row; early stopping on a separate 15 % slice of the other rows; `reports/surrogate_gbm_folds_v1.csv`):

    | Fold | Chiller-on rows | MAPE | MAPE above 200 W | WAPE | Worst relative error: row, true → predicted |
    |---|---|---|---|---|---|
    | 1 | 1858 | 6.97 % | 3.50 % | 1.63 % | 17259: 196 W → 2 918 W |
    | 2 | 1850 | 21.94 % | 3.40 % | 1.48 % | 24795: 7.7 W → 1 802 W |
    | 3 | 1858 | 4.92 % | 3.07 % | 1.53 % | 27435: 39 W → 270 W |
    | 4 | 1827 | 10.85 % | 4.38 % | 1.56 % | 5375: 3.4 W → 145 W |
    | 5 | 1912 | 6.18 % | 3.70 % | 1.53 % | 10059: 153 W → 1 910 W |

    Four of the five folds miss 5 %. WAPE stays at 1.5–1.6 % and MAPE above 200 W at 3.1–4.4 %, so the spread comes from the rows at or below 200 W, where a few kilowatts of error on a few watts of power dominate the mean (worst: 7.7 W predicted as 1.8 kW). Largest absolute error in any fold 4.8 kW. Rows are 0-based positions in dataset v1; each fold model is fitted on fewer rows than the test model.
  - **Cost of the constraint method:** +0.42 K MAE and +1.4 K P99 on the random split. In exchange the monotone model had **0 violations in 10 000 sweeps** on every split. The violation rate is the share of sweeps with at least one step against the sign (24 steps per sweep), not a wrong overall trend: the unconstrained model has at least one such step in 65–78 % of the R''_TIM sweeps and 58–78 % of the V_fws_frac sweeps (largest such step 0.8 K).
  - **Trees do not extrapolate:** at u > 0.9 the GBM's T_j MAE is 3.1 K against the ridge's 0.63 K. False-safe does not separate the two, since both exceed 0.5 % there (ridge 0.67 %, 11 of 1634; GBM 0.88 %, 13 of 1483; constant σ̂ (validation RMSE)). The deployed model trains on the full u range (D31), so the main reason against this GBM as the T_j surrogate is its T_j miss on the random split.
  - The 14 `out_of_property_range` rows are all flagged by the C4 rule, 0 false-safe.
- **Ridge, added to `reports/surrogate_metrics_v1.csv`** (existing values unchanged): W_chiller MAPE above 200 W 83 % (random), 53 %, 131 %, 657 % (topology).
- **Plan for the residual-hybrid step (owner):** three candidates for T_j, compared on validation rows only:
  1. 0-D estimate + GBM on the residual, constrained only on +R''_TIM and −V_fws_frac (**not** on u or T_fws_set, where the true residual is not monotone);
  2. 0-D estimate + unconstrained GBM on the residual;
  3. ridge (D31 pipeline) + unconstrained GBM on the ridge residual.

  For each, report MAE, P99, and for every sweep the violation rate, the share of wrong steps and the largest wrong step. Ridge is not monotone in V_fws_frac, so a constraint on its residual gives no guarantee (random-split ridge, checked 2026-12-22: at least one wrong step in 79 % of the V_fws_frac sweeps, largest 0.45 K; none for u, T_fws_set or R''_TIM). A planning probe in memory (validation rows, one seed) gave MAE / P99 of about 0.20 / 0.96 K for candidate 1 and 0.12 / 0.52 K for candidate 2; candidate 3 has not been tried.
- **Not changed:** the solver, its tolerances, MATLAB, `docs/physics.md`, dataset v1, the ridge and 0-D results.

## D33 — Day 16: residual hybrid and MLP
- **Date:** 2026-12-23 (owner decided the scope, the candidates, the PyTorch dependency and the validation-only rule; drafted with AI assistance)
- **Scope:** SPEC §10 model 4 (the three candidates of D32) and model 3 (MLP), **on validation rows only**. No test row was scored, no final model is chosen, no model file is saved. No physics, solver or dataset change; one new optional dependency (below). Code in `src/dcct/surrogate/hybrid.py`, `mlp.py`, `scripts/run_surrogate_hybrid.py`, `run_surrogate_mlp.py`.
- **Dependency:** PyTorch as a new optional extra `torch = ["torch>=2.16,<2.17"]`; `[ml]` refers to it, and xgboost is removed from `[ml]` (D32 chose scikit-learn). The core install is unchanged. Only `mlp.py` imports torch. CI job 1 installs the CPU wheel and fails on a CUDA build or any nvidia/cuda package. A saved torch model must record the torch version in its sidecar.
- **Hybrid candidates:** T_j_max = base + GBM(truth − base), residual on the seven raw inputs (D32), same `gbm` settings as D32. `0d_monotone`: 0-D base, residual constrained on +R''_TIM and −V_fws_frac only; `0d_free`: 0-D base, unconstrained; `ridge_free`: ridge (D31) base, unconstrained. Each is fitted on train; the ridge alpha, leaf count, tree count and σ̂ come from the validation rows.
- **No random-test row in any band:** the random-test rows are removed from the train and validation sets of the other three splits too (`comparison_splits`). The random split decides the comparison; the other bands are information only.
- **Random split, validation rows** (`reports/surrogate_hybrid_validation_v1.csv`). Every error is against the solver, not real hardware. False-safe uses constant σ̂ (validation RMSE).

  | Model | T_j MAE / P99 / max [K] | σ̂ [K] | False-safe, all rows / ±2 K band | Sweeps with a wrong step (share of wrong steps, largest) |
  |---|---|---|---|---|
  | ridge alone (reference) | 0.396 / 1.67 / 3.56 | 0.52 | 1 of 4270 / 1 of 60 | V_fws_frac 79 % (19 %, 0.45 K) |
  | 0d_monotone | 0.196 / 0.96 / 2.15 | 0.28 | 1 of 4295 / 1 of 84 | none |
  | 0d_free | 0.107 / 0.48 / 1.20 | 0.15 | 0 of 4302 / 0 of 91 | V_fws_frac 38 % (4.1 %, 0.32 K); R''_TIM 1.3 % (0.08 %, 0.09 K) |
  | ridge_free | 0.028 / 0.14 / 0.38 | 0.040 | 0 of 4312 / 0 of 101 | V_fws_frac 39 % (3.2 %, 0.23 K) |

  Inputs not listed had no wrong step (10 000 sweeps per model, 2 500 per input). For comparison, the D32 GBMs on the same validation rows: monotone 0.73 / 2.81 K, unconstrained 0.32 / 1.21 K.
- **Stress-split validation bands**, T_j MAE / P99 [K], information only:

  | Model | extrap_T_amb | extrap_u (0.8 < u ≤ 0.9) | topology |
  |---|---|---|---|
  | ridge | 0.39 / 1.70 | 0.56 / 2.78 | 0.39 / 1.90 |
  | 0d_monotone | 0.21 / 1.02 | 0.42 / 2.03 | 0.18 / 0.85 |
  | 0d_free | 0.11 / 0.54 | 0.41 / 2.00 | 0.096 / 0.45 |
  | ridge_free | 0.029 / 0.135 | 0.099 / 0.51 | 0.033 / 0.17 |

  The topology band holds 1-GPU-in-series rows only (D31), so it says nothing about the 2-GPU hold-out.
- **MLP candidates:**

  | Name | Inputs | Output |
  |---|---|---|
  | `mlp_multi` | the 12 features (8 inputs, 4 engineered) | 8 targets: every learned target except W_chiller, which stays with the D32 hurdle |
  | `mlp_t_j` | the 7 raw T_j inputs (D32) | T_j_max |
  | `ridge_mlp` | the 7 raw T_j inputs (the ridge base takes the 12 features) | residual of the D31 ridge |

- **MLP settings** (`config/surrogate.json` → `mlp`, fixed before the first run, not tuned): 3 hidden layers × 128, SiLU, AdamW, MSE on standardized outputs, learning rate 1e-3 halved after 15 epochs without a better validation loss, weight decay 1e-4, batch 256, at most 1 000 epochs, stop after 50 without improvement, best-epoch weights kept. CPU, float32, one thread per fit, seeded.
- **No refit on train + validation:** the ridge and the scalers see train rows only (owner), and early stopping needs the validation rows, so a refit would also need a separate rule for the epoch count. D31 and D32 refit; the MLPs therefore learn from about 18 % fewer rows than a refit model would.
- **MLP, random split, validation rows** (`reports/surrogate_mlp_validation_v1.csv`):

  | Model | T_j MAE / P99 / max [K] | σ̂ [K] | False-safe, all rows / ±2 K band | Sweeps with a wrong step (share of wrong steps, largest) |
  |---|---|---|---|---|
  | mlp_multi | 0.087 / 0.34 / 0.98 | 0.12 | 0 of 4305 / 0 of 94 | V_fws_frac 22 % (2.4 %, 0.093 K) |
  | mlp_t_j | 0.0125 / 0.066 / 0.18 | 0.018 | 0 of 4318 / 0 of 107 | V_fws_frac 11 % (0.76 %, 0.036 K) |
  | ridge_mlp | 0.0064 / 0.027 / 0.063 | 0.0088 | 0 of 4319 / 0 of 108 | V_fws_frac 1.0 % (0.05 %, 0.024 K) |

- **MLP stress-split validation bands**, T_j MAE / P99 [K], information only:

  | Model | extrap_T_amb | extrap_u (0.8 < u ≤ 0.9) | topology |
  |---|---|---|---|
  | mlp_multi | 0.29 / 1.55 | 0.15 / 0.65 | 0.12 / 0.47 |
  | mlp_t_j | 0.024 / 0.13 | 0.028 / 0.19 | 0.027 / 0.13 |
  | ridge_mlp | 0.0094 / 0.035 | 0.011 / 0.044 | 0.013 / 0.062 |

- **`mlp_multi`, other targets** (random split, validation rows), MAE / P99 / max: T_tcs_sup 0.048 / 0.20 / 0.44 K; T_tcs_ret 0.050 / 0.21 / 0.56 K; P_IT 130 / 480 / 940 W; W_pump_tcs 1.4 / 6.2 / 16 W; W_fan 35 / 677 / 2 307 W; V_tcs 0.21 / 0.85 / 1.7 L/min; Re_max 0.31 / 1.3 / 3.2. **P_total MAPE 0.24 %** (target ≤ 1 %), with W_chiller from the D32 hurdle fitted on train. The one `out_of_property_range` row in the validation set is flagged by the C4 rule.
- **Read with care:**
  - Every error is against the solver, not real hardware. One seed, one dataset.
  - `mlp_multi` is weaker on extrap_T_amb (0.29 / 1.55 K). It takes T_amb as an input although T_j_max does not depend on it (D26).
  - No MLP is guaranteed monotone. On the random split, V_fws_frac sweeps have a wrong step in 22 % (`mlp_multi`, largest 0.093 K), 11 % (`mlp_t_j`, 0.036 K) and 1.0 % (`ridge_mlp`, 0.024 K). Across the four splits the shares are 10–22 %, 11–25 % and 1.0–2.5 %. No wrong step in u, T_fws_set or R''_TIM.
  - σ̂ of `ridge_mlp` is about 0.009 K, so z·σ̂ is about 0.015 K. It covers surrogate error only, not the error of the physics model.
  - `0d_monotone` is guaranteed monotone in R''_TIM and V_fws_frac only. It showed no wrong step in u or T_fws_set, but nothing guarantees that.
  - `0d_free` and `ridge_free` reach the 3 000-tree cap on the random and extrap_T_amb splits, and `0d_free` also on topology; there the validation error was still falling. On extrap_u neither does (565 and 1 053 trees). The cap is kept (no tuning).
  - The validation rows also choose the tree count (hybrids) and the stopping epoch (MLPs), so these errors are slightly optimistic.
- **Open for Week 4 (not solved now):** the D32 chiller hurdle is piecewise constant, so its slope in s_tcs and V_fws_frac is zero almost everywhere, and its slope in T_fws_set comes only from the COP. P_total therefore has no usable gradient for SLSQP (SPEC §11.1) when the chiller runs. Options: a smooth chiller model, or Optuna only.
- **Code changes to earlier code:** `_fit_one` takes an optional refit target; `monotonicity_sweeps` also returns `wrong_step_share`; `features.py` gains `feature_jacobian` (`build_features` unchanged). The D32 validation CSV reproduces byte for byte.
- **Not changed:** the solver, its tolerances, MATLAB, `docs/physics.md`, dataset v1, the D31 and D32 results.

## D34 — Day 17: per-point uncertainty of T_j_max
- **Date:** 2026-12-24 (owner decided the two methods' inputs, the baseline, the calibration scheme and the report; drafted with AI assistance)
- **Scope:** SPEC §10 model 5 (SPEC's "Day 18"), **on validation rows**, plus a near-limit check on new solver points. No test row was used, no final model or z is chosen, no model is refit on train + validation and no model file is saved. No physics, solver, dataset or dependency change; earlier models and their reports are unchanged. Code in `src/dcct/surrogate/uncertainty.py`, `scripts/run_surrogate_uq.py`; `mlp.fit_ensemble` is new, `_fit_one` takes an optional quantile; constants in `config/surrogate.json` → `uq`.
- **What the intervals cover:** surrogate error against the Python solver. **They do not cover the error of the physics model or of real hardware.** The errors here are about 0.01 K; the known physics bias is far larger (E7 alone adds about +4 K on T_j at the golden case, D12).
- **Methods.** All give a prediction and a σ per row: two-sided 90 % interval = prediction ± 1.645·k·σ, C1 upper bound = prediction + 1.645·k·σ, k = 1 for raw.

  | Name | Prediction | σ |
  |---|---|---|
  | `ensemble` | mean of 5 `ridge_mlp` (D33), same train rows, seeds seed … seed+4 | standard deviation of the 5, ddof 1 |
  | `constant` (baseline) | the same ensemble mean | one value: the random split's validation RMSE of that mean |
  | `quantile_gbm` | midpoint of the 5 % and 95 % quantiles on (truth − ridge), sorted where they cross | half their distance / 1.645 |

  - Quantile GBM: seven raw inputs, `gbm` settings of D32, leaf count and early stopping by the pinball loss on validation rows.
  - **Recalibrating the quantile GBM scales its half-width around the interval midpoint** (prediction ± k·half-width). This is not the additive correction of conformalized quantile regression (Romano et al. 2019), from which the split-conformal quantile is used.
  - **Departure from deep ensembles as published** (Lakshminarayanan et al. 2017): the members predict a value only, with MSE loss, no variance head and no adversarial training, because the solver has no noise. σ is the member spread alone.
- **Calibration.** Two factors per model: k_two (90 %, |error| / (1.645·σ)) and k_up (95 %, (truth − prediction) / (1.645·σ)), each the ⌈(n+1)·level⌉-th smallest score. The random split's validation rows are halved at random; each half is scored with the factor of the other. C1 uses k_up.
- **Reproduces the owner's trial** (raw ensemble coverage 47.0 % against about 47 %; k 4.03 / 4.41 against 4.0 / 4.4; recalibrated 89.8 % against 90 %; raw quantile GBM 76.9 % against 77 %; rank correlation 0.12 against 0.1). Nothing was tuned. The CSV is byte-identical on a repeat run.
- **Accuracy, random split, validation rows** (n = 4 914), MAE / P99 / max [K]: ensemble 0.0060 / 0.025 / 0.040; single `ridge_mlp` 0.0064 / 0.027 / 0.063; quantile GBM midpoint 0.064 / 0.37 / 1.25. Crossed quantiles: 0.45 % of rows.
- **Factors** (fitted on half A / half B / all rows):

  | Model | k_two | k_up |
  |---|---|---|
  | ensemble | 3.96 / 4.08 / 4.03 | 4.36 / 4.49 / 4.41 |
  | constant | 0.99 / 1.04 / 1.02 | 1.03 / 1.10 / 1.06 |
  | quantile GBM | 1.35 / 1.35 / 1.35 | 1.35 / 1.38 / 1.36 |

- **Coverage and width, random split** (`reports/surrogate_uq_validation_v1.csv`). Subsets by true T_j_max: all 4 914 rows, 220 within 2 K of 90 °C, 873 above 85 °C. Target for two-sided coverage 87–93 %.

  | Model | σ factor | Two-sided 90 %: all / band / hot | Upper 95 %: all / band / hot | Mean width [K]: all / band / hot |
  |---|---|---|---|---|
  | ensemble | raw | 47.0 / 51.4 / 53.3 % | 75.4 / 75.0 / 78.1 % | 0.0087 / 0.0096 / 0.0115 |
  | ensemble | recalibrated | 89.8 / **85.0** † / 91.5 % | 95.1 / 91.4 / 95.5 % | 0.035 / 0.039 / 0.046 |
  | constant | raw | 89.6 / **86.8** † / **85.7** % | 94.1 / 92.7 / 91.9 % | 0.027 / 0.027 / 0.027 |
  | constant | recalibrated | 90.0 / **86.4** † / **86.0** % | 95.0 / 93.2 / 92.8 % | 0.027 / 0.028 / 0.027 |
  | quantile GBM | raw | **76.9** / **80.0** / **78.2** % | 87.9 / 91.8 / 89.0 % | 0.19 / 0.25 / 0.34 |
  | quantile GBM | recalibrated | 90.0 / 90.9 / 90.5 % | 94.9 / 95.0 / 95.1 % | 0.26 / 0.34 / 0.45 |

  Bold: outside 87–93 %. The raw constant σ is the RMSE of the rows it is scored on, so it is slightly optimistic; the recalibrated one is not affected.
  † The band has only 220 rows, so each band coverage has a 95 % binomial interval of about ±5 points (85.0 %: 79.6–89.4; 86.4 %: 81.1–90.6). **The band does not separate the ensemble from the constant σ**, and does not show that either misses 87 %.
- **Does σ track the error?** Spearman rank correlations, random split:

  | Model | \|error\| and σ | \|error\| and distance | σ and distance |
  |---|---|---|---|
  | ensemble | **0.12** | 0.07 | 0.13 |
  | quantile GBM | 0.60 | 0.07 | 0.07 |

  **The ensemble's σ does not track its error.** Distance is to the nearest train row in the seven raw inputs, standardized; in-range rows are all close, and error hardly rises with it.
- **C1 false-safe** (D31 definition), random split: **0 false-safe rows for every model, raw and recalibrated.** Predicted safe, all rows / ±2 K band: ensemble 4 320 / 109 raw and 4 319 / 108 recalibrated; constant 4 319 / 108 both; quantile GBM 4 311 / 100 and 4 307 / 96. Zero of about 100 band rows still allows a true rate near 3 %; the near-limit check below has about 1 200–1 300 predicted-safe points. z is not chosen.
- **Answer: on the random split, per-point ensemble σ gives no clear benefit over one constant σ.** Both reach 90 % overall after recalibration, but the ensemble's mean interval is 28 % wider (0.035 against 0.027 K) and C1 is the same. The band does not separate them (85.0 against 86.4 %, both ±5 points on 220 rows). It is better only on rows above 85 °C (91.5 against 86.0 %). The quantile GBM's σ does track its error and it is the only model whose point estimates are inside 87–93 % on all three subsets, but its error is about 10 times larger and its intervals 7–10 times wider. The near-limit check on new points agrees: the ensemble's interval is wider than the constant's (0.039 against 0.027 K), it rejects more safe points (16 against 11 of 1 311) and neither has a false-safe point. A paired exact McNemar test on the same 2 481 points (recalibrated) finds the ensemble's coverage higher: two-sided 89.8 against 88.5 %, 137 points covered only by the ensemble against 103 only by the constant (p = 0.033); upper 95.6 against 94.5 %, 77 against 51 (p = 0.027). The ensemble's intervals are about 40 % wider, so higher coverage does not show that its σ is more informative. **The answer stays: per-point ensemble σ gives no clear benefit over one constant σ.**
- **Stress bands, validation rows, information only**, scored without rows that helped to fit the random split's factor (2 502 / 2 502 / 1 708 rows). Two-sided coverage, raw → with the random-split factor:

  | Model | extrap_T_amb | extrap_u (0.8 < u ≤ 0.9) | topology |
  |---|---|---|---|
  | ensemble | 43 → 93 % | 50 → 95 % | 38 → 82 % |
  | constant | 74 → 74 % | 71 → 72 % | 67 → 67 % |
  | quantile GBM | 73 → 88 % | 48 → 71 % | 72 → 89 % |

  C1: the quantile GBM has 2 false-safe rows raw on extrap_u (both in the band); every other count, raw and recalibrated, is 0.
  - **The ensemble's factor transfers better than the constant σ**, and its σ rises with distance on the u band (rank correlation 0.45).
  - **Read with care:** each stress split fits its own models, on 19 756 / 21 675 / 11 836 train rows against 22 929, and their ensemble MAE is higher (0.0097 / 0.0103 / 0.013 K against 0.0060 K). The constant σ is borrowed from the random split, so it cannot follow. T_j_max does not depend on T_amb (D26), so the extrap_T_amb band is no extrapolation for these inputs: its change is the refit. The topology band holds 1-GPU-in-series rows only (D31). Only the u band is a real extrapolation test.
- **Near-limit check on new solver points** (owner; `run_surrogate_uq.py --near-limit`, `reports/surrogate_uq_near_limit_v1.csv`). 100 000 uniform draws over the sampling box (seed 20261224; not dataset rows), 4 677 predicted by the ensemble within 2.1 K of 90 °C, the first 2 600 of those solved with the Python solver (none failed), 2 481 with true T_j_max within 2 K of the limit scored. Random split's models and all-rows factors. Brackets are exact 95 % binomial intervals; 1 311 of the scored points are truly safe.

  | Model | σ factor | Two-sided 90 % | Upper 95 % | Mean width [K] | False-safe / predicted safe (upper 95 % limit of the rate) | Safe points rejected |
  |---|---|---|---|---|---|---|
  | ensemble | raw | 46.3 [44.3, 48.3] % | 74.7 [72.9, 76.4] % | 0.0096 | 0 / 1 306 (0.23 %) | 5 |
  | ensemble | recalibrated | 89.8 [88.6, 91.0] % | 95.6 [94.7, 96.3] % | 0.039 | 0 / 1 295 (0.23 %) | 16 |
  | constant | raw | 88.2 [86.9, 89.4] % | 93.8 [92.8, 94.7] % | 0.027 | 0 / 1 300 (0.23 %) | 11 |
  | constant | recalibrated | 88.5 [87.2, 89.7] % | 94.5 [93.5, 95.4] % | 0.027 | 0 / 1 300 (0.23 %) | 11 |
  | quantile GBM | raw | 79.3 [77.7, 80.9] % | 93.3 [92.3, 94.3] % | 0.25 | 0 / 1 223 (0.24 %) | 88 |
  | quantile GBM | recalibrated | 92.6 [91.5, 93.6] % | 97.8 [97.1, 98.3] % | 0.34 | 0 / 1 201 (0.25 %) | 110 |

  - **The false-safe rate near the limit is below 0.5 % for every model, raw and recalibrated**, at the upper 95 % limit (SPEC §10 sets that target on the whole test set; no test row is used here).
  - **Against the owner's trial** (2 478 points; two-sided / upper about 90.7 / 95.5 % ensemble, 87.7 / 93.7 % constant, 92.2 / 97.6 % quantile GBM, 0 false-safe): 2 481 points, 89.8 / 95.6, 88.5 / 94.5 and 92.6 / 97.8 %, 0 false-safe. The largest gap is 0.9 points. Nothing was tuned; the CSV is byte-identical on a repeat run.
  - **Read with care:** the intervals cover which points were drawn, not the training, the seeds or the fitted factors. The points are uniform over the box, not weighted like the workload. They were selected by the ensemble's prediction, so a point in the band with an ensemble error above 0.1 K would be missed (largest random-split validation error 0.040 K).
- **Also read with care:** one dataset, one halving, one set of five seeds. Validation rows also stop the members' training, choose the ridge alpha and the tree counts, so coverage is slightly optimistic. A factor guarantees average coverage only, not coverage near 90 °C. An error shared by all members (for example from the common ridge base) is invisible to the spread.
- **Open:** which σ (and z) the optimizer uses is decided with the final model (SPEC Day 20–21). For SLSQP: a constant σ has zero gradient and works as it is; the ensemble spread is differentiable through the members (each has `t_j_gradient`), but its gradient is not implemented; only the quantile GBM's σ is piecewise constant. Uncertainty of P_total is not estimated.
- **Not changed:** the solver, its tolerances, MATLAB, `docs/physics.md`, dataset v1, the D31–D33 results.
- **Note (2026-12-25):** every comparison above was made with the shared D31 ridge base, which sees T_amb although T_j_max does not depend on it. See D36 before using the answer on per-point against constant σ.

## D35 — Day 18: physics checks, SHAP, timings and the draft model card
- **Date:** 2026-12-25 (owner decided the scope, the SHAP method and conditions, the timing report and the draft status of the card; drafted with AI assistance)
- **Scope:** SPEC §10 (SPEC's "Day 19"): physics-consistency checks, SHAP for T_j_max and P_total, "residual vs each input", a timing benchmark and `MODEL_CARD.md`. No final model is chosen, so the checks run on a **candidate system**: T_j_max = mean of the five `ridge_mlp` members (D34), W_chiller = the `per_mode` hurdle (D32), W_pump_fws closed form (D31), every other target `mlp_multi` (D33). Random split, fitted on train, scored on validation rows. **No dataset test row is used for any result here**. This candidate's fits have not been scored on test rows, but its chiller method was scored there once in D32 (refit on train + validation: MAPE 4.6 %, WAPE 1.6 %), and so was the ridge baseline (D31). No model file of the candidate is saved; nothing is tuned. No physics, solver or dataset change. Code in `src/dcct/surrogate/checks.py`, `scripts/run_surrogate_checks.py`; constants in `config/surrogate.json` → `checks`.
- **Environment:** shap 0.51.0 from the existing `[ml]` extra (with optuna 5.1.0, numba 0.68.1); numpy, scikit-learn and torch unchanged; `pyproject.toml` unchanged.
- **SHAP method (owner's conditions):** the 8 raw inputs, the engineered features being built inside the explained function; `shap.ExactExplainer` with `shap.maskers.Independent(background, max_samples=len(background))`, because the default silently keeps 100 rows. Independent masking fits because the inputs were sampled independently (D25). 200 validation rows explained, 100 train rows as background, repeated with a second, disjoint background.
  - **The brute-force Shapley helper is in `checks.py`, not in the test file**, so the solver check can use it (owner-approved in the plan).
  - **The comparisons with shap run locally only:** CI does not install shap, so those tests skip there. The brute force on a known function, the candidate tests and the two other stages run in CI.
  - **The chiller model is evaluated once per distinct (T_fws_set, T_amb) pair** (`chiller_power_W`); a test asserts exact equality with `chiller_forms`. D32 code is unchanged.
- **SHAP results** (`reports/surrogate_shap_v1.csv`; mean |value|, first background). They explain the model over the sampling box; they are **not** the D27 Sobol ranking (uncertain parameters) and are not compared with it.

  | Input | u | T_fws_set | V_fws_frac | s_tcs | gpus_in_series | R_tim | phi_UA | T_amb |
  |---|---|---|---|---|---|---|---|---|
  | T_j_max [K] | 13.9 | 7.80 | 1.98 | 1.89 | 1.39 | 1.30 | 0.14 | 0.0028 |
  | P_total [W] | 25 978 | 1 090 | 296 | 193 | 36 | 213 | 16 | 3 869 |

  - **Second background:** same ranking for P_total; for T_j_max, s_tcs and V_fws_frac swap ranks 3 and 4 (2.00 against 1.86 K), a near tie.
  - **T_amb in T_j_max:** the solver's Shapley value is exactly 0 (D26); the surrogate's mean |value| is 0.0028 K, 0.010 % of the total, from the ridge base's features.
  - **Against the solver** (brute force, 4 validation rows, 5 train background rows, 0 rows replaced): largest difference 0.0071 K for T_j_max and **287 W** for P_total (on T_fws_set). The owner's trial gave about 0.008 K and 160 W; the rows and the background differ. For P_total the small contributions differ relatively more (gpus_in_series 51 W surrogate against 20 W solver), within the surrogate's own P_total error (MAE 155 W, P99 849 W).
- **Physics checks** (`reports/surrogate_checks_validation_v1.csv`, `reports/figures/surrogate_physics_checks.png`):
  - **Sweeps** (10 000): no wrong step in u, T_fws_set, R''_TIM; V_fws_frac 1.08 % of sweeps, 0.047 % of steps, largest 0.019 K.
  - **Coolant energy balance** (T_tcs_ret against h⁻¹(h(T_tcs_sup) + P_IT/ṁ)): mean −0.0018 K, MAE 0.042 K, P99 0.20 K, max 1.11 K; as a share of P_IT MAE 0.59 %, P99 3.3 %, max 10 %. Solver rows: 3e-14 K. The outputs are predicted separately, so nothing enforces the balance.
  - **Negative powers:** W_fan < 0 on 14.4 % of rows, down to −379 W (solver minimum 0 W). The other parts are never negative (W_pump_tcs reaches 22.7 W, below the solver's 29.6 W). **Reported, not fixed:** clipping changes a D33 model; it goes to the final-model decision.
  - **Residual against each input:** flat except T_amb, where the T_j_max MAE rises from 0.0025 K near 15 °C to 0.010 K at both ends, although T_j_max does not depend on T_amb. The error grows about four-fold away from 15 °C. The ridge base is the only part that sees T_amb (the MLP correction takes the seven `T_J_FEATURES`); removing T_amb from the base is the next step.
- **Candidate on validation rows:** T_j_max MAE / P99 / max 0.0060 / 0.025 / 0.040 K; P_total MAPE 0.24 %; W_chiller MAPE on chiller-on rows **5.77 %** (target ≤ 5 %: missed), WAPE 1.42 %; on/off 99.59 %; false-safe with constant σ̂ (validation RMSE, 0.0082 K) 0 of 4 319; the one `out_of_property_range` validation row is flagged by the C4 rule.
- **Timing** (`reports/surrogate_timing_v1.csv`; this laptop, Core Ultra 7 155H, AC power, Balanced plan; surrogate and solver alternate over 5 rounds):

  | | Per row, median (mean; round means) | 15 768 000 calls (SPEC §10), from the mean |
  |---|---|---|
  | Surrogate, 1 row per call | 55.1 ms (67.9; 50–109) | 297 h |
  | Surrogate, 100 rows per call | 0.97 ms | 4.3 h |
  | Surrogate, 4 096 rows per call | 0.040 ms | 0.17 h |
  | Solver, 1 process | 74.4 ms (90.2; 79–97) | 395 h |
  | Solver, 8 processes | 12.2 ms (wall, 8 192 rows) | 53 h |

  - **One row at a time the surrogate is not a speed-up:** about the same as one solver process and about 5.6 times slower than the solver on 8 processes. Most of the single-row time is the chiller hurdle (43 ms median; ensemble 16 ms, `mlp_multi` 1.8 ms; each includes building the features).
  - **Single-thread speed on this laptop varies about two-fold.** The same solver measured 39 ms median in a planning probe, 49 ms in D25, 65–74 ms in a fresh process and 90 ms in the first run of this script, with no other Python process running. That is why the timing rounds alternate the two systems.
  - SPEC §10 assumed about 10 ms per physics call; it is 40–90 ms.
  - **For Week 4:** the optimizer must batch (many points per surrogate call), or the chiller model must be made faster. Optuna asks for one point at a time by default, and SLSQP evaluates one point at a time.
- **Reproducibility:** the SHAP CSV is byte-identical across two full runs, and the checks CSV across a full run and a repeat of its stage from a new fit. The timing CSV differs between runs by nature.
- **`run_surrogate.py` was rerun** after the config change, for the sidecar hash of the D31 ridge; it rescored the D31 baselines on the test rows and reproduced `surrogate_metrics_v1.csv` byte for byte.
- **Draft model card:** `MODEL_CARD.md` marks the test-set results as pending until the final model is chosen.
- **Not changed:** the solver, its tolerances, MATLAB, `docs/physics.md`, dataset v1, the D31–D34 code paths and results.
- **Note (2026-12-25):** these results describe the candidate with the D31 ridge base. D37 replaces its T_j_max; the files named here are kept, because the D36 rules read them.

## D36 — A T_j ridge base without T_amb
- **Date:** 2026-12-25 (owner decided the candidate, the comparison and the rules; drafted with AI assistance)
- **Why:** T_j_max does not depend on T_amb (D26). The D31 ridge base is the only part of `ridge_mlp` that sees T_amb, and the T_j_max error grows about four-fold away from 15 °C (D35).
- **Candidate `ridge_mlp_no_amb`:** `ridge_mlp` (D33) with a ridge base on the 10 columns `NO_AMB_COLUMNS` (`FEATURE_COLUMNS` without T_amb and T_fws_minus_amb_K), its alpha retuned on validation rows as in D31. The correction MLP (seven `T_J_FEATURES`), seeds, sizes and five-member ensemble are unchanged. The D31 ridge and all D31–D35 results stay as they are. The quantile GBM keeps its D34 base and is not in this run.
- **Rules, written before the first run.** A failed rule is reported as failed; no rule is changed and no model is tuned. No dataset test row is used.
  - **The candidate holds only if all of these pass:**
    1. **MAE and P99** of T_j_max on the random split's validation rows are below the current ensemble's (D34: 0.00596 and 0.0254 K).
    2. **Monotonicity:** no wrong step in u, T_fws_set or R''_TIM. For V_fws_frac the share of sweeps with a wrong step is at most the current ensemble's 1.080 % and the largest wrong step at most its 0.0190 K (D35). If only one of these two V_fws_frac limits is missed, the owner decides.
    3. **Error by T_amb:** over 10 equal-width T_amb bins of the validation rows, the largest MAE is below 1.5 times the smallest.
    4. **False-safe** (predicted safe by T_j_max + 1.645·k_up·σ ≤ 90 °C, truly above 90 °C), for the recalibrated ensemble and the recalibrated constant σ: on the near-limit points the exact one-sided 95 % upper limit of the rate (of predicted safe) is below 0.5 %; on validation rows the rate is at most 0.5 %. Every false-safe point is listed with its true T_j_max, however small the overshoot.
  - **Per-point against constant σ** (only if the candidate holds): the mean interval score of the recalibrated 90 % intervals on the near-limit points, width + (2/0.10)·(distance outside the interval), lower is better (Gneiting and Raftery 2007, eq. 43). The per-point σ wins only if the paired percentile bootstrap 95 % interval of the difference (ensemble − constant) lies wholly below zero. Otherwise the constant σ is kept, because it is simpler. Hot rows, coverage and width are reported and do not decide.
- **Owner's trial, to reproduce:** MAE 0.0013 K, raw 90 % coverage about 89 %, factor about 1.03.
- **Result: the candidate holds; every rule passed** (`reports/surrogate_uq_no_amb_rules_v1.csv`; `run_surrogate_uq.py --no-amb`; code in `features.py`, `models.py`, `mlp.py`, `uncertainty.py`, `run_surrogate_uq.py`).

  | Check, random split | Current (D34, D35) | `ridge_mlp_no_amb` ensemble | Rule |
  |---|---|---|---|
  | T_j_max MAE / P99 / max [K] | 0.0060 / 0.025 / 0.040 | 0.0013 / 0.0070 / 0.021 | MAE, P99 below current: pass |
  | Wrong steps in u, T_fws_set, R''_TIM | none | none | pass |
  | V_fws_frac: share of sweeps / largest wrong step | 1.08 % / 0.019 K | 1.00 % / 0.013 K | pass |
  | T_amb bins: largest over smallest MAE | 4.1 | 1.17 | below 1.5: pass |
  | False-safe, near-limit: ensemble / constant | — | 0 of 1 307 / 0 of 1 308, upper 95 % limit 0.23 % | below 0.5 %: pass |
  | False-safe, validation: ensemble / constant | — | 0 of 4 320 / 0 of 4 320 | at most 0.5 %: pass |

  - **No false-safe point** on any split or on the near-limit points, raw or recalibrated, so there is none to list.
  - **Owner's trial reproduced:** MAE 0.00134 K (0.0013), raw two-sided 90 % coverage 89.4 % (about 89 %), k_two 1.03 (1.03), k_up 1.01. Nothing was tuned.
- **Per-point against constant σ: the constant is kept, by a very narrow margin.** Mean interval score on the 2 479 near-limit points (the new ensemble picks its own points; D34 scored 2 481): ensemble 0.00938 K, constant 0.00994 K, difference −0.00056 K with a bootstrap 95 % interval of −0.00118 to +0.000006 K. The interval includes zero, so the rule keeps the constant.
  - **How narrow (description only; the pre-set seed decides):** with seeds 1–20 in place of it the upper end runs from −0.000005 to +0.000026 K and is below zero for 5 of the 20. The data do not separate the two at this level.
- **Reported, not deciding; several of these favour the per-point σ:**

  | Recalibrated 90 % interval, two-sided coverage | ensemble | constant |
  |---|---|---|
  | validation, all rows | 90.3 % | 89.9 % |
  | validation, hot rows (above 85 °C) | 87.5 % | **80.9 %** |
  | near-limit points | 88.5 % | **86.3 %** (84.9–87.7) |
  | mean width, near-limit | 0.0072 K | 0.0056 K |
  | stress bands: extrap_T_amb / extrap_u / topology | 89 / 88 / 88 % | **86 / 48 / 80 %** |

  - **Upper bound, the side C1 uses** (target 95 %), near-limit points: ensemble recalibrated 93.8 % (92.8–94.7), constant recalibrated 93.3 % (92.2–94.3), constant with k = 1 95.6 % (94.8–96.4). Both recalibrated bounds fall slightly short there.
  - The constant's recalibration factor is 0.84: its σ is an RMSE, inflated by the error tail, so fitting it to 90 % on all rows narrows it and leaves the hot rows under-covered. Unrecalibrated (k = 1) it covers 91.2 % of the near-limit points.
  - McNemar on the same near-limit points, two-sided: 184 covered by the ensemble only against 131 by the constant only (p = 0.003); upper bound 88 against 75 (p = 0.35).
  - **Against D34:** with the shared ridge error gone, raw ensemble coverage is 89.4 % (was 47 %), the factor 1.03 (was 4.0) and the rank correlation of |error| and σ 0.30 (was 0.12).
- **Stress bands, information only:** ensemble MAE 0.0016 / 0.0044 / 0.0021 K (D34: 0.0097 / 0.0103 / 0.013).
- **Earlier results unchanged:** the saved D31 ridge and a refit of it predict identically to before on all 32 768 rows; `run_surrogate.py` (rerun for the sidecar hash) and both D34 stages reproduce their committed files byte for byte. A repeat of both `--no-amb` stages reproduces their two CSVs and figure byte for byte.
- **Open:** the owner makes this ensemble the T_j candidate (the D35 checks and the model card are still to be refreshed). Proposed for the final model: constant σ 0.0020 K (the new ensemble's validation RMSE), k = 1, z = 1.645. It was picked after seeing the near-limit points, but it only widens the margin. It is confirmed with the final model.

## D37 — The candidate's T_j_max moves to the ridge base without T_amb
- **Date:** 2026-12-25 (owner decided the switch and the conditions; drafted with AI assistance)
- **Change:** `checks.fit_candidate` uses the five `ridge_mlp_no_amb` members (D36) for T_j_max. Everything else in the candidate (`mlp_multi`, the `per_mode` chiller, the closed-form FWS pump) is unchanged. No final model is chosen; no dataset test row is used.
- **The D35 files are kept.** The refreshed outputs have `_no_amb` names (`output_paths`), because `current_values` reads the D35 sweeps for the D36 rules; overwritten, the new model would partly be compared with itself. `current_values` now refuses a D35 checks file whose T_j_max MAE is not the D34 ensemble's, and tests pin the four numbers and the output names.
- **Evaluate-once for T_j_max** (`checks.t_j_max_C`): rows that differ only in T_amb are evaluated once. A float32 network returns values about 1e-8 K apart with a row's place in a batch; distinct rows are evaluated in their own order and are unchanged bit for bit.
- **Validation rows, against D35** (`reports/surrogate_checks_no_amb_validation_v1.csv`):

  | Quantity | D35 | D37 |
  |---|---|---|
  | T_j_max MAE / P99 / max [K] | 0.0060 / 0.025 / 0.040 | 0.0013 / 0.0070 / 0.021 |
  | σ̂ constant (validation RMSE) [K] | 0.0082 | 0.0020 |
  | V_fws_frac sweeps with a wrong step / largest [K] | 1.08 % / 0.019 | 1.00 % / 0.013 |
  | T_j_max MAE across T_amb bins [K] | 0.0025–0.010 | 0.0012–0.0014 |

  Every other quantity of the checks is unchanged: P_total, the chiller (MAPE 5.77 %, **target missed**), on/off, the energy balance, the negative fan power. No false-safe row (0 of 4 320).
- **SHAP** (`reports/surrogate_shap_no_amb_v1.csv`):
  - **T_amb in T_j_max is exactly 0 by brute force**, including the solver-check rows (it was 0.0028 K). **`shap` itself does not return 0:** mean |value| 8e-12 and 3e-10 K for the two backgrounds. It splits its calls, so paired rows can sit at different places in a batch, and it sums signed outputs. The CSV keeps its numbers. The tests require exactly 0 from the brute force and below 1e-8 K from `shap`.
  - The other mean |SHAP| values of T_j_max over the two backgrounds move by less than 0.001 K and the rankings are as before (s_tcs and V_fws_frac still swap between the two backgrounds). The P_total values are unchanged.
  - Against the solver: largest difference 0.0015 K for T_j_max (was 0.0071), 287 W for P_total (unchanged).
- **Timing** (`reports/surrogate_timing_no_amb_v1.csv`; the same laptop, a faster session):

  | | Per row, median (mean) | 15 768 000 calls, from the mean |
  |---|---|---|
  | Surrogate, 1 row per call | 44.6 ms (46.4) | 203 h |
  | Surrogate, 100 rows per call | 0.82 ms | 3.9 h |
  | Surrogate, 4 096 rows per call | 0.037 ms | 0.18 h |
  | Solver, 1 process | 44.0 ms (51.8) | 227 h |
  | Solver, 8 processes | 9.2 ms | 40 h |

  One row at a time the surrogate is still no speed-up.
- **Repeat:** a second fit writes byte-identical checks and SHAP CSVs.
- **Open:** the constant σ 0.0020 K, k = 1, z = 1.645 (D36) and the final model.

## D38 — The final surrogate
- **Date:** 2026-12-26 (owner decided the model, the margin, the acceptance rules and the test plan; drafted with AI assistance)
- **Final system**, fitted on the random split's **train rows only**, with no refit on train + validation, because σ and the near-limit evidence belong to that fit:

  | Output | Model |
  |---|---|
  | `T_j_max` | mean of the five `ridge_mlp_no_amb` members (D36, D37), unchanged |
  | `P_IT_W`, `W_pump_tcs_W`, `T_tcs_sup`, `T_tcs_ret`, `V_tcs_lpm`, `Re_max` | one new network, `ridge_mlp_loads`: a ridge per target on `NO_AMB_COLUMNS` plus one MLP on the seven `T_J_FEATURES` for the residuals, D33 settings and seed |
  | `W_fan_W`, `W_chiller_W`, mode | the solver's own `dispatch_fws` and `chiller`, called on the predicted load |
  | `W_pump_fws_W` | closed form (D31) |

  `mlp_multi` and the D32 chiller hurdle leave the system; their code stays as the D32 and D33 record.
- **The chiller and fan accuracy comes from using the solver's own equations.** Only the TCS side and `T_j_max` are learned. The closed-form part says nothing about how accurate the solver's chiller and fan models are against real hardware.
- **Margin:** one constant σ = 0.0020 K, k = 1, z = 1.645.
- **The closed form matches the solver to its loop tolerance, not exactly** (owner). From the solver's own P_IT and W_pump_tcs, fan and chiller power are within 0.01 W of the stored rows and the mode is identical. The limit: loop tolerance 1e-6 K × about 16.4 kW/K (largest TCS capacity rate) = 0.016 W of heat, × at most about 0.31 W of fan or chiller power per W of heat = 0.005 W, doubled. Fed with the stored facility return temperature instead, they agree within 1e-6 W, so the equations are the solver's. The first test asked for 1e-8 relative and failed (largest difference 0.0036 W on validation rows); the solver tolerance is not changed.
- **Water outside the property table (0–80 °C):** the row gets no fan, chiller or total power (NaN), mode `out_of_property_range`, and is marked infeasible (C4). The other rows of the batch are unaffected.
- **Acceptance, on the random split's validation rows** (SPEC §10 targets unchanged, plus the fan rule). Written before the first scripted run of the frozen system, but **not blind**: an in-memory probe and the owner's trial came first (validation rows only). A failed target is reported and work stops; nothing is tuned.

  | Quantity | Target |
  |---|---|
  | `T_j_max` MAE / P99 | ≤ 0.3 K / ≤ 1.0 K |
  | `P_total_W` MAPE | ≤ 1 % |
  | Chiller power MAPE, chiller on | ≤ 5 % |
  | Chiller on/off accuracy | ≥ 99 % |
  | False-safe rate, whole set, σ 0.0020 K | ≤ 0.5 % |
  | Two-sided 90 % coverage, σ 0.0020 K | 87–93 % |
  | Fan power | never below 0 W |

- **Day 20 test plan, fixed now.**
  - **The random split decides acceptance:** the frozen system as it is, on the random test rows, against the targets above.
  - **Stress tests, no pass or fail:** `extrap_T_amb`, `extrap_u`, `topology`. The same recipe is fitted on each split's own train rows (`make_splits`); its own validation rows only stop the training and pick the ridge penalty.
  - **Metrics on all four:** MAE, P99 and max of every output; `P_total` MAPE; chiller MAPE, MAPE above 200 W and WAPE; on/off and 3-class mode accuracy; false-safe on the whole set and in the ±2 K band; 90 % two-sided and 95 % upper coverage; minimum fan power; the energy balance; C4 on the failed rows.
  - **σ** is 0.0020 K everywhere; the stress splits also show their own validation RMSE beside it.
  - **One scoring run.** A miss is reported as a miss; the model does not change.
  - **Known risk:** validation coverage is about 93 %, at the upper edge of the target, so the test rows may land above it. Two-sided coverage above 93 % is reported as a missed target: it means the margin is wider than needed, not that the model is unsafe. Coverage below 87 %, or a false-safe rate above 0.5 %, would be a safety concern. Nothing changes after scoring in either case.
- **Result on validation rows: every target is met** (`reports/surrogate_checks_final_validation_v1.csv`; `scripts/run_surrogate_checks.py`). No dataset test row was read and nothing was tuned.

  | Quantity | Target | D37 candidate | Final |
  |---|---|---|---|
  | `T_j_max` MAE / P99 [K] | ≤ 0.3 / ≤ 1.0 | 0.0013 / 0.0070 | the same, bit for bit |
  | `P_total_W` MAPE | ≤ 1 % | 0.24 % | 0.0011 % |
  | Chiller power MAPE, chiller on | ≤ 5 % | 5.77 % (missed) | 0.0025 % |
  | On/off / 3-class accuracy | ≥ 99 % / — | 99.59 / — | 100 / 100 % |
  | False-safe, σ 0.0020 K | ≤ 0.5 % | 0 of 4 320 | 0 of 4 320 |
  | Two-sided 90 % coverage | 87–93 % | — | 92.8 % (hot rows 85.8 %) |
  | Smallest fan power | ≥ 0 W | −379 W | 0 W |

  - **In-range coverage by load** (validation rows, two-sided 90 % / upper 95 %; from a refit, not in a report CSV): `u` 0.80–0.90 91.6 / 96.0 %, 0.90–0.95 89.2 / 96.3 %, 0.95–1.00 81.7 / 90.1 % (263 rows); largest under-prediction 0.021 K. The training workload (`u` normal, mean 0.9, SD 0.05) runs mostly in this range, and every optimizer choice is re-solved with the solver.
  - **Other outputs** (MAE / largest): `T_tcs_sup` 0.0022 / 0.030 K, `T_tcs_ret` 0.0024 / 0.032 K, `P_IT_W` 0.68 / 18 W, `W_pump_tcs_W` 0.033 / 1.2 W, `V_tcs_lpm` 0.0011 / 0.012 L/min, `Re_max` 0.015 / 0.24, `W_fan_W` 0.0028 / 0.21 W, `W_chiller_W` 0.028 / 4.0 W, `P_total_W` 0.71 / 18 W. No row left the property table; 47 rows are marked C4, the solver's own count.
  - **Against the trials:** `P_IT_W` MAE 0.68 W against the owner's 0.5 W and 0.7 W in the planning probe; chiller and `P_total` MAPE 0.0025 and 0.0011 % against 0.002 and 0.001 %. Not tuned.
  - **Energy balance:** return temperature MAE 0.0022 K, P99 0.010 K, largest 0.032 K (D37: 0.042, 0.20, 1.1 K).
  - **Monotonicity:** as D36 (only `V_fws_frac`: 1.00 % of sweeps, largest 0.013 K).
  - **Slopes of `P_total`** against central differences of the solver, 200 rows (`surrogate_slopes_final_v1.csv`): mean absolute error 0.15 W/K for `T_fws_set` (mean solver slope 292), 8.4 W for `s_tcs` (2 479) and 7.0 W for `V_fws_frac` (2 798), per unit of each; the sign matches on every row. **Mode switches are not covered by the 200 slope rows.** A separate check on 58 solver sweeps through a mode switch (25 `T_fws_set`, 25 `V_fws_frac`, 8 `s_tcs`) found `P_total` within 5.1 W. In the `T_fws_set` and `V_fws_frac` sweeps the slope sign matched at every switch and the lowest-power point was the same. It is not a scripted test; Week 4 adds one with the optimizer.
  - **SHAP** against the solver: `P_total` differs by at most 0.77 W (D37: 287 W), `T_j_max` by 0.0015 K.
  - **Repeat:** a second fit writes byte-identical checks, slopes and SHAP CSVs. `run_surrogate_mlp.py` still reproduces its D33 CSV.
- **Validation bands of the stress splits**, information only (`surrogate_bands_final_v1.csv`; `--bands`; `comparison_splits`, so no random-split test row):

  | | `extrap_T_amb` | `extrap_u` | `topology` |
  |---|---|---|---|
  | `T_j_max` MAE / largest [K] | 0.0016 / 0.042 | 0.0045 / 0.15 | 0.0021 / 0.080 |
  | `P_total` MAPE | 0.0013 % | 0.0020 % | 0.0013 % |
  | 90 % coverage, all / hot rows | 89.6 / 80.6 % | 55.0 / 48.4 % | 84.5 / 65.8 % |
  | False-safe | 0 of 2 689 | 0 of 2 071 | 0 of 1 889 |

  On the `u` band, the one real extrapolation for `T_j_max`, the constant σ is too small by a wide margin. The deployed system is fitted on the whole `u` range.
- **Speed** (`surrogate_timing_final_v1.csv`; median per row; one session, in which the solver took 63 ms on one process against 44 ms in the D37 session):

  | Rows per call | D37 candidate | Final |
  |---|---|---|
  | 1 | 44.6 ms | 24 ms |
  | 100 | 0.82 ms | 0.43 ms |
  | 4 096 | 0.037 ms | **0.147 ms (slower)** |

  Large batches are slower because `dispatch_fws` runs row by row in Python (0.115 ms per row). At 4 096 rows per call the SPEC §10 count of 15.8 million calls takes about 38 min, against about 55 h for the solver on 8 processes.
- **Why this system.**
  - **Accuracy:** ridge (D31, MAE 0.39 K) and the monotone GBM (D32, 0.72 K) miss the `T_j_max` target; the hybrids (D33, 0.028–0.20 K) and `mlp_multi` (0.087 K) are many times less accurate than the ensemble (0.0013 K).
  - **Safety:** no false-safe row on validation rows, the near-limit points or the stress bands.
  - **Chiller and fan:** learning them added error and unphysical values (5.77 %, −379 W) to quantities that follow from the load by the solver's own code.
  - **Monotonicity:** only the monotone GBM guarantees it, at the price of the accuracy target. The ensemble's wrong steps are at most 0.013 K.
  - **Extrapolation:** ridge and MLPs extrapolate where trees cannot (D32: 3.1 K at `u` > 0.9).
- **Limits.**
  - `P_total` has kinks where the cooling mode switches, the small step at very low load from D22 remains (−1.3 kW at u = 0, golden rack), and `P_total` has no analytic gradient yet. Week 4 chooses how to take it.
  - The learned chiller hurdle of SPEC §10 is not used in the final system; D32 stays as its record.
  - Valid only at the default leakage parameters.
- **Review:** one pass for leakage and correctness found no path for test rows and no error in the closed form. It found that a row without a prediction (NaN) could still pass the `P_total`, fan and on/off targets. Fixed before the freeze, with a test; `evaluate_predictions` now lets NaN reach the MAPE, which changes no earlier number. No validation row is affected.
- **Not changed:** the solver, its tolerances, MATLAB, `docs/physics.md`, dataset v1, `config/surrogate.json`, the D31–D37 reports. No model file is saved yet (Day 20).


## D39 — Day 20: the model file and the one test run
- **Date:** 2026-12-27 (owner decided the commit order, what the model file and loading must do, and the crash rule; drafted with AI assistance). Written before any test row is scored.
- **Three commits** (owner): the scoring code; then the model file, saved from that clean commit; then the results. The scored model is therefore exactly the committed file.
- **Model file:** `models/surrogate_final_v1.joblib` with a JSON sidecar, both committed (owner); `.gitattributes` marks `*.joblib` as binary. The sidecar records the git commit, dataset version, σ, k, z, config hashes, the file's SHA-256, the versions of scikit-learn, torch, numpy, scipy, pandas, joblib and Python, and 5 validation rows with their predictions.
- **Loading** (`load_model`) refuses another scikit-learn or torch version (the build tag, as in `2.16.0+cpu`, is ignored) or a file with another SHA-256, both before the file is unpickled. `load_model` does not refuse on config hashes, because a saved model predicts from the config stored inside it; `--score-test` does (below). The hash shows that the file is the saved one, not that it is safe: load only models from this repository. The D31 ridge sidecar has no hash and still loads.
- **CI** installs `torch==2.16.0` and `scikit-learn==1.9.1` exactly, so a new patch release cannot make it refuse the model; `pyproject.toml` keeps the ranges. Once the model is committed, CI loads it and checks the 5 stored predictions within 1e-5 K, 0.01 W, 1e-5 L/min and 1e-4 in `Re_max`: another CPU rounds the float32 networks differently. On the saving machine, across batch sizes, thread counts and a path without AVX2, the largest difference was 9e-7 K, 5e-4 W, 1e-7 L/min and 5e-6 in `Re_max`; the limits are at least 10 times that and still far below the model's own errors.
- **Scoring script** `scripts/run_surrogate_test.py`:
  - Without a flag it is a rehearsal on validation rows (`comparison_splits`, which has no test entry), written under `build/`; it stops if a value differs from the D38 validation or bands reports.
  - `--save-model` refuses uncommitted changes, an existing model file, and validation metrics or target bounds that differ from `surrogate_checks_final_validation_v1.csv`.
  - `--score-test` refuses uncommitted changes, an existing results file, a model that does not match its sidecar, and `surrogate.json` or `surrogate_final.json` differing from the hash in the sidecar (`file_sha256` reads CRLF as LF, so Windows and Linux agree). It checks the loaded model on the validation rows again, fits the three stress models before any test row is predicted, and writes `surrogate_test_final_v1.csv` last.
- **The stress models** are fitted on their own split's train rows, as D38 says. Some of those are random-split test rows. They train the stress models only; the accepted model is committed before the run and cannot change.
- **If the script crashes after test rows are read, only the bug may be fixed, the run is repeated, and D39 records it. Nothing else may change.** (owner)
- **A second run** is refused once the results file exists; repeating it means checking out the model commit.
- **Trial before the run** (owner): on 8,192 new solver points, no dataset test row, the scoring code ran without a crash. The topology stress model, trained on 1 GPU in series only, gave `T_j_max` MAE 1.45 K and 69 false-safe of 3,574, so a poor topology result is expected. It is a limitation test, not the final model.
- **D38 code touched, no number changed:** `score` takes predictions; the script shares `split_rows` and `acceptance_values`; `energy_residual` gives NaN outside the property table instead of stopping the run.
- **Results** (added after the run, 2026-12-27; `reports/surrogate_test_final_v1.csv`, `reports/figures/surrogate_parity_final.png`). Scoring code `a3812c2`; model file `431d896`, saved from `a3812c2`; one run from `431d896` with a clean tree. No crash and no second run. Nothing was tuned afterwards.
- **Acceptance, random split (4 911 solved test rows): all eight targets pass.**

  | Quantity | Target | Validation | Test | |
  |---|---|---|---|---|
  | `T_j_max` MAE [K] | ≤ 0.3 | 0.0013 | 0.0014 | pass |
  | `T_j_max` P99 [K] | ≤ 1.0 | 0.0070 | 0.0077 | pass |
  | `P_total_W` MAPE | ≤ 1 % | 0.0011 % | 0.0011 % | pass |
  | Chiller power MAPE, chiller on | ≤ 5 % | 0.0025 % | 0.0014 % | pass |
  | Chiller on/off accuracy | ≥ 99 % | 100 % | 100 % | pass |
  | False-safe rate | ≤ 0.5 % | 0 of 4 320 | 0 of 4 315 | pass |
  | Two-sided 90 % coverage | 87–93 % | 92.8 % | 92.2 % | pass |
  | Smallest fan power | ≥ 0 W | 0 W | 0 W | pass |

  - The D38 known risk (coverage above 93 %) did not occur. Rows above 85 °C: two-sided 84.0 %, upper bound 92.9 %.
  - The largest errors are bigger than on validation rows: `T_j_max` 0.062 K (validation 0.021), `P_total_W` 57 W (18), `P_IT_W` 57 W (18). Means and 99th percentiles are close.
- **Stress splits, test rows, no pass or fail.**

  | | `T_amb` ≥ 35 °C | `u` > 0.9 | two GPUs in series |
  |---|---|---|---|
  | Solved rows | 5 956 | 3 631 | 16 370 |
  | `T_j_max` MAE / largest [K] | 0.0014 / 0.038 | 0.0115 / 0.40 | 1.38 / 9.1 |
  | `P_total_W` MAPE | 0.0009 % | 0.0055 % | 1.63 % |
  | 90 % coverage, all / hot rows | 91.9 / 84.1 % | 27.5 / 24.7 % | 0.18 / 0.09 % |
  | Upper 95 % coverage, all / hot rows | 96.2 / 92.1 % | 63.0 / 56.7 % | 42.4 / 46.4 % |
  | False-safe, whole set | 0 of 5 262 | 0 of 1 772 | 262 of 14 178 (1.8 %) |
  | False-safe, ±2 K band | 0 of 154 | 0 of 218 | 162 of 423 (38 %) |
  | Own validation RMSE of `T_j_max` [K] | 0.0024 | 0.0070 | 0.0036 |

  - **Topology:** a model fitted on one GPU in series only does not carry over to two, as the trial showed, and its own validation RMSE does not warn of it. The committed model is fitted on both.
  - **`u` > 0.9:** errors stay small, but the constant σ is far too small there.
- **Earlier models on the same test rows**, `T_j_max` MAE [K] (`surrogate_metrics_v1.csv`, `surrogate_gbm_test_v1.csv`):

  | | random | `T_amb` | `u` | topology |
  |---|---|---|---|---|
  | ridge (D31) | 0.39 | 0.39 | 0.63 | 1.77 |
  | monotone GBM (D32) | 0.72 | 0.69 | 3.10 | 2.75 |
  | final (D38) | 0.0014 | 0.0014 | 0.0115 | 1.38 |

  - Not like for like: ridge and the monotone GBM were refit on train + validation (D31, D32), while the final system is fitted on train rows only (D38; its validation rows only stop the training and choose the ridge penalty). On the `T_amb` and `u` stress splits the validation rows lie next to the test range, so the earlier models saw data closer to it. On the topology split they have one GPU in series, like train, so there the earlier models only had more rows.

- **The random test rows were not untouched:** D31 and D32 had already scored them for the baselines. The final system was chosen on validation rows (D33–D38).
- **Slow tests** (`pytest -m slow`, run once on 2026-12-27, code as at `431d896`): 12 passed, 0 failed, none not run, in 560 s. They include the MATLAB-backend dataset check (MATLAB Engine) and the three weather downloads (network). The default suite, with these documents in place: 1095 passed.

## D40 — Day 21: operational optimizer, solver check and V-OPT
- **Date:** 2026-12-28 (owner decided the search method, the margins and eight rules for the optimized hours; drafted with AI assistance). Written before any V-OPT run.
- **Scope:** spec Day 22 (SPEC §11.1); the day count here runs one ahead. New: `dcct.optimize.operational` and `.verify`, `scripts/run_optimizer.py`, `config/optimize.json`. Not changed: the solver, the surrogate and its model file, MATLAB, `docs/physics.md`.
- **Two changes to SPEC §11.1** (owner).
  - **Search:** a 30 × 20 × 10 grid on the surrogate, then one SLSQP run from its best feasible point, instead of Optuna (150 trials) plus SLSQP from 5 starts. SLSQP takes its gradients as forward differences of the whole surrogate, not from the MLPs, because P_total also goes through the solver's fan and chiller equations.
  - **Margins:** z·σ on C1, C2, C4, C5 and C6, not only C1.
- **Trials behind the search** (surrogate in memory, nothing saved; only runs that finished):

  | Trial | Result |
  |---|---|
  | Optuna, 150 trials, 2 seeds, 4 conditions | 1 W to 1.1 kW worse than a grid search with local refinement |
  | Grid + capped SLSQP, 8 conditions | Within 0.1 W of the best of 4 random SLSQP starts on all 8; 2 to 266 W better than the grid alone |
  | Solver check of 60 choices (local refinement, C1 margin only) | 2 rejected, both on C1 by less than 0.001 K, one also on C5 |

  An earlier run of the second trial timed out (exit code 124); its numbers are not used, and the row above is the repeat. These trials used a difference step of 1e-3.
- **Search rules** (owner). SLSQP is capped at 20 iterations. Its end point is taken only if it meets every margin and needs less power than the best grid point; otherwise the grid point is kept. It aims 1e-4 inside each limit (K, m/s or share), because a trial overshot active limits by up to 2e-5.
- **Difference step** (owner, 2026-12-28, before any V-OPT run): 1e-4 of the range, changed from 1e-3.
  - Owner's trial on 288 surrogate conditions, none from V-OPT (not re-run here): 1e-3 ended more than 10 W above the best of 1e-3, 1e-4 and 1e-5 in 8 cases (largest 182 W); 1e-4 was within 2 W of the best in all.
  - One case reproduced (u = 1.0, T_amb 45 °C, room 24 °C and 45 % RH, W40, z = 1.645): at 1e-3 the grid point is kept (138 275 W); 1e-4 and 1e-5 both reach 138 093 W. The solver rejects that setting on C1 by 0.0003 K, so `verified_optimum` raises z once, to 2.145, and verifies a setting at 138 089 W (solver).
- **Margins.** z starts at 1.645. σ: C1 keeps the frozen 0.0020 K (D38); `T_tcs_sup` 0.0031 K (C2), `T_tcs_ret` 0.0033 K (C4), `V_tcs_lpm` 0.0016 L/min (C5) and `Re_max` 0.022 (C6) are the committed model's validation RMSE on the random split (4 914 rows, no test row). C3 and the pump part of C7 are the box of the decision variables; the fan stays in its range by the solver's own dispatch.
- **Room humidity** enters as the dew point `T_dew_C`, not as RH_room: without humidity control RH_room can exceed 1 (D28). The solver check recomputes C2 from it.
- **Solver check** (owner). Every chosen setting is re-solved and checked on C1–C7, in every policy C hour too, not only SPEC §12's 5 % audit. Annual energies will come from the solver results, and the audit becomes a report of surrogate-minus-solver differences over all hours.
- **Rejection** (owner). A broken limit or a failed solve is logged with its excess and z; then z rises by 0.5 and the search runs again, at most 6 times (z = 4.645).

  | Status | Meaning | Counts as |
  |---|---|---|
  | `verified` | the solver accepts the setting | clean |
  | `not_verified` | still rejected after the last step, or no feasible grid point at a higher z | violation hour |
  | `infeasible` | no feasible grid point at z = 1.645 and the solver also rejects the least-violating one | violation hour |

  A least-violating point that the solver accepts is `verified` and marked `fallback`. A bad hour keeps its setting, excess and history and is counted by status; it is never dropped or replaced by another policy's setting. If a policy C run has one, no annual total is published until the owner decides (as `check_complete` does for failed hours, D29).
- **T_amb outside the dataset's −10 to 45 °C** (38 h at Phoenix up to 47.7 °C, 32 h at Ashburn down to −13.2 °C, none at Dublin) is optimized normally, not clipped, flagged `T_amb_outside_dataset` and reported separately. The learned parts do not see T_amb (their outputs were identical at −20, 20 and 50 °C); it enters only through the solver's fan and chiller equations.
- **V-OPT, fixed before the run.**
  - 20 conditions, 10 for W32 and 10 for W40, in D28's uncontrolled humidity scenario (room dew point = outdoor). Per class: 6 random hours, one per site and workload (seed 20261228), and 4 hard hours, the same in both classes: hottest at Phoenix (training), coldest at Ashburn (inference), highest dew point at Ashburn (inference), and the highest training-workload u, taking the hottest such hour.
  - 6 of the 20 conditions are outside the T_amb range, not the two the approved plan said: the hottest Phoenix hour (47.7 °C), the coldest Ashburn hour (−13.2 °C) and the highest-load hour (Phoenix, 46.7 °C), each in both classes (counted with `vopt_conditions`).
  - The solver grid is 30 × 20 × 10 per condition (120 000 solves).
  - **Pass:** on all 20 the solver's P_total at the chosen setting is at most 1 % above the best feasible solver grid point, and every status is `verified`. A condition with no feasible grid point has no gap and does not pass.
  - Also reported, no pass or fail: the gap in W and as a share of cooling power. 1 % of P_total is about 0.6 to 1.4 kW, more than the whole cooling power in some mild hours, so the limit alone is weak evidence. The gap can be negative, because SLSQP searches between grid points.
  - One run; `run_optimizer.py --vopt` refuses uncommitted changes and an existing results file. A miss is reported as a miss and nothing is tuned.
- **Timing before the annual runs** (owner): `--timing` runs the whole path, solver check included, on 96 random hours (8 per site × workload × class) on 8 processes and scales to 105 120 problems. The owner then chooses every hour or SPEC's every third hour.
- **Mode switches** (the scripted test promised in D38): `tests/test_optimize.py` sweeps `T_fws_set`, `V_fws_frac` and `s_tcs` through a switch; `P_total` within 10 W of the solver, and for the first two the same lowest-power point.
- **V-OPT result** (2026-12-28, the one run, commit `ff3618b`): **PASS, 20 of 20**. Rows in `reports/vopt_v1.csv`, figure `reports/figures/vopt_gap.png`.
  - All 20 are `verified` at z = 1.645: no rejection, no fallback. SLSQP's end point was taken in all 20. All 120 000 grid solves converged. The 6 conditions outside the T_amb range passed with the others.
  - The gap is negative in all 20: the chosen setting needs less solver power than the best feasible grid point, by 0.14 W to 1 363 W (median 4.9 W; up to 1.10 % of P_total and 7.6 % of cooling power). The largest is the hottest Phoenix hour in W32; next are the W40 highest-load (194 W) and hottest (123 W) hours.
  - So the run shows that the optimizer misses nothing this grid can see. It does not bound the distance to the true optimum below the grid's resolution.
  - Independent re-solve (a one-off script, not committed): `solve_rack` called directly with each row's `w_class` (C3), C2 checked against the row's `T_dew_C` instead of `solve_rack`'s RH_room flag (owner). Same P_total and no broken limit on all 20.
- **Timing result** (2026-12-28, commit `fe565a2`; 96 hours on 8 processes; rows in `reports/optimizer_timing_v1.csv`).
  - Seconds per hour, search and solver check: median 1.74, mean 2.03, 95th percentile 3.3, max 8.19. Wall time 33 s with start-up.
  - All 96 `verified`, no fallback. One hour was rejected (W40, Phoenix training, u = 0.977, T_amb 42 °C): twice on C1, by 0.0011 K and 0.0001 K, then verified at z = 2.645.
  - Estimate for all 105 120 problems: **7.4 h**; every third hour: 2.5 h. It scales the mean time per hour by the 8 processes, and assumes they keep that rate for hours; it leaves out writing the results.

## D41 — Day 22: policy C annual runs
- **Date:** 2026-12-29 (owner decided to optimize every hour and set the rules below; drafted with AI assistance). Rules written before the run.
- **Scope:** spec Day 23 (SPEC §12); the day count here runs one ahead. New: `dcct.annual.policy_c`, `scripts/run_policy_c.py`. Changed: `solve_all` passes each row's `w_class` where the table has it; C3 hours are counted against each hour's own set point, and `T_fws_set_C` is the mean over the hours (A and B reports regenerate byte for byte); the MATLAB comparison moved into `matlab_compare`. Not changed: the solver, the surrogate, the optimizer and its config, `config/annual.json`, MATLAB, `docs/physics.md`.
- **Hours** (owner): every hour, not SPEC's every third: 3 sites × 2 workloads × W32 and W40 × 8 760 h = 105 120 problems, with the load, weather and room dew point of policies A and B (uncontrolled humidity, as D40).
- **Chunks** (owner): one per site × workload × class (12), each written whole (temporary name, then renamed) under `data/generated/policy_c_<key>/`. The key hashes the git commit, the config and property-table files, the weather CSVs (gitignored, so the commit does not cover them) and the hours per chunk. A chunk is reused only under the same key and never on a dirty tree (the dirty flag is in the key). If the tree or a config changes while the run is going, no report is written without the owner's `--accept-changed`, because the second solve starts new processes. Progress and elapsed time are printed per chunk.
- **Second solve.** Every chosen setting is solved again (`solve_all`, with the row's `w_class` and the controlled `RH_room`). An hour is clean only if the optimizer's status is `verified`, the second solve is `ok` with the same P_total (relative 1e-9), C1 and C3–C7 hold by the solver's flags and C2 holds from `T_dew_C`, not from the solver's `RH_room` flag (owner).
- **A bad hour does not stop the run** (owner). While any hour is not clean, no annual total is written; the report lists those hours with their excess and history (D40). The dataset is written before any report.
- **MATLAB spot check** (owner, as D29): 1 024 hours stratified over site × workload × class, seed and 1e-8 tolerance from `config/annual.json`; MATLAB receives each row's `w_class` and the same `RH_room`. Without `w_class` it would judge C3 at W32 and disagree on W40 hours above 32 °C (a test shows this). The tables are provisional until it passes.
- **Audit:** all hours instead of SPEC §12's 5 % (D40): surrogate minus solver for P_total, T_j_max, T_tcs_sup, T_tcs_ret, V_tcs_lpm and Re_max, with hours outside the dataset's T_amb range apart.
- **Comparison** with A and B only if their run used the same weather and config hashes. C's saving is given against both A and B, beside the baseline's hours over a limit.
- **Trial before the run** (dirty tree, 4 hours per chunk, not a result): 48 of 48 clean; MATLAB agreed on all 48 (worst scaled error 1.95e-15), 6 of them W40 above 32 °C with C3 = 0.
- **Stop and resume** (owner, before the run; 24 hours per chunk): a run killed after 5 chunks and restarted reused them and gave exactly the columns of an uninterrupted run, `seconds` apart. Force-killing the main process left its 8 workers idle in memory until they were stopped by hand; this touches no result and is not fixed.
- **Result under these rules** (run of 2026-12-29 on commit `4b68374`; record: `reports/policy_c_v1.md` and `_not_clean.csv`, commit `066b810`). **105 119 of 105 120 hours were verified.** One, Phoenix inference W40 at 2025-08-30 21:00, stayed 0.0019 K over the C1 limit after all 6 margin steps (z = 4.645), so no annual total was written. The second solve gave the same P_total in every hour, C2–C7 held in every hour, and MATLAB passed 1 024 hours (worst scaled error 1.8e-13; 145 W40 above 32 °C). 875 hours needed z above 1.645.
- **Repair of that hour** (owner, decided **after seeing the result**).
  - The cap of margin steps is raised from 6 to 8 for this hour only; nothing else changes. No other policy's setting is used (D40).
  - `config/optimize.json` keeps 6 and no chunk is run again: the search stops at the first setting the solver accepts, so a higher cap cannot change an hour verified within 6 steps (tested).
  - v1 is kept. `run_policy_c.py --repair --version 2 --max-z-steps 8` writes v2; its sidecar records the hour, the old and new setting and the reason. The command stops if the new search does not begin with the stored one, or if the hour is still not clean.
  - The repaired hour gets the second solve and MATLAB. The other rows are those of v1, so v1's spot check carries over.
  - **Preview before the code** (nothing written): verified at z = 5.645 (at 5.145 still 0.0008 K over), T_j_max 89.9998 °C, P_total 90 881.990 W against 90 881.989 W, as the owner expected.
  - The report states the result under the rule fixed before the run beside the repaired one; it does not only say that no hour is over a limit.
- **v2 result** (2026-12-29, commit `e39dc02`; `reports/policy_c_v2.md`, `policy_c_savings_v2.csv`, `policy_c_audit_v2.csv`).
  - The hour is verified at z = 5.645 with the previewed values. v2 differs from v1 in that one row, and MATLAB agrees on it (worst scaled error 2.6e-16). After the repair all 105 120 hours meet C1–C7.
  - Total energy (IT + cooling), C against B of the same class: 1.0 to 2.7 % lower at W32 and 1.2 to 2.8 % lower at W40. Against A: 1.9 to 9.3 % lower. A breaks C2 in 5 of its 6 cases (1 to 1 579 h) and B_W40 breaks C1 for 370 h in training, so those comparisons are not like for like.
  - C uses less than B of the same class in all 12 cases, 4 of them at Phoenix (H3; SPEC sets no threshold for "measurable"). This is optimized settings against fixed warm water; the part that hourly control adds is below.
  - Audit, surrogate minus solver over all hours, largest absolute difference: P_total 5.3 W, T_j_max 0.013 K, T_tcs_sup and T_tcs_ret 0.019 K, V_tcs_lpm 0.0095 L/min, Re_max 0.068. For the 280 hours outside the T_amb range the largest differences are the same or smaller, except P_total (0.04 W larger).
  - 875 hours were rejected at least once (929 rejections); no fallback.
- **Best fixed setting: a baseline added after seeing the results** (owner, 2026-12-29). For each site × workload × W-class, one `T_fws_set`, `s_tcs` and `V_fws_frac` for the whole year with the lowest annual P_total and no hour over C1–C7. It is **tuned with full-year hindsight**, so it is a stricter comparison than an operator could have set in advance. It splits C's saving over B into "better fixed setting" (B − F) and "hourly control" (F − C).
- **Rules of that search, fixed before it ran** (owner approved, with rules 1 to 4 added; `config/best_fixed.json`):
  1. **Search:** the 30 × 20 × 10 grid of `config/optimize.json` inside C's box (C3), then one SLSQP run from its best feasible point with that file's SLSQP settings. The grid point is kept if SLSQP ends worse or infeasible (D40).
  2. **Objective:** the surrogate's P_total summed over all 8 760 hours (SLSQP is given the sum divided by the hours, so its tolerance means what it does in D40). A sample only shortlists grid points: 240 evenly spaced hours plus those of highest u, highest dew point and highest and lowest T_amb. A point that breaks a margin in a sampled hour is infeasible for the year. The 100 feasible points with the lowest sampled sum are summed over every hour, and further hundreds only if none of them holds all year.
  3. **Feasible:** the z·σ margins of C1, C2, C4, C5 and C6 hold in every one of the 8 760 hours (C3 and C7 by the box). A point without a prediction, or a failed solve, counts as a broken limit.
  4. **Solver and retry, each case on its own:** the chosen setting is solved for all 8 760 hours with `solve_rack`. If any hour fails or breaks C1–C7 (C2 from the dew point), z rises by 0.5 and the search runs again, at most 6 times. A case that still fails, or has no feasible grid point, is reported; the other cases finish, no split is published for it and the owner decides.
  - Reported totals come from `solve_rack`, not from the surrogate. MATLAB re-solves 1 024 of the hours as in D29; the tables are provisional until it passes.
- **Result of that search** (2026-12-29, commit `637a02b`; `reports/best_fixed_v1.csv` and `.md`). All 12 cases were verified at z = 1.645, with no retry. MATLAB passed 1 024 hours (worst scaled error 8.0e-14). Split of C's saving, in % of B's total:

  | Site, workload | W32: fixed + hourly = total | W40: fixed + hourly = total |
  |---|---|---|
  | Phoenix, training | 1.43 + 0.65 = 2.08 | −0.01 + 1.23 = 1.22 † |
  | Phoenix, inference | 1.94 + 0.77 = 2.71 | 0.41 + 1.44 = 1.85 |
  | Ashburn, training | 0.34 + 0.99 = 1.33 | 0.62 + 1.14 = 1.76 † |
  | Ashburn, inference | 0.60 + 1.23 = 1.82 | 0.97 + 1.40 = 2.37 |
  | Dublin, training | 0.56 + 0.41 = 0.97 | 1.68 + 0.41 = 2.09 † |
  | Dublin, inference | 0.95 + 0.58 = 1.53 | 2.23 + 0.57 = 2.81 |

  † B_W40 breaks C1 for 370 h, so B is not like for like. The fixed setting must hold C1 in every hour and B does not; at Phoenix it uses slightly more energy than B.
  - **Hourly control alone gives 0.4 to 1.2 % at W32 (0.4 to 1.4 % at W40), not the whole saving.** The better fixed setting is the larger part at Dublin (both classes) and at Phoenix W32; hourly control is the larger part at Ashburn (both classes) and at Phoenix W40.
  - The best fixed water temperature is 32 °C (the class limit) at Phoenix W32 and 36 to 37 °C at W40, 30 to 31 °C at Ashburn and 23 to 24 °C at Dublin, so at Ashburn and Dublin the W-class limit does not bind.
- **Hours near the limits under C** (share of a case's hours). Above 89.9 °C: Phoenix 14 to 35 %, Ashburn 3 to 6 %, Dublin below 0.1 %. At the 15 °C bound of `T_fws_set`: Ashburn 24 to 29 %, Dublin 10 to 22 %, Phoenix 1.5 to 4.8 %. C's IT energy is higher than B_W32's only at Phoenix.
- **Figures** (owner chose the design). The README opens with two animated SVGs (`scripts/plot_readme_figures.py`), drawn from `best_fixed_v1.csv` and from `readme_figure_data_v1.csv`, which keeps three hours and the W32 hour counts because the dataset is not committed. The results section has the comparison of all policies at W32 and the split at W32 and W40 (`scripts/plot_policy_results.py`). Tests compare the SVGs' numbers with the CSVs.
- **Limitations** (owner): many of C's cold hours sit at the 15 °C lower bound of `T_fws_set` (up to 29 % of a case's hours, at Ashburn), and C's settings hold only at the default leakage. C does not generally run the chips at 90 °C: the report gives the share of hours above 89.9 °C for each case.

## D42 — Day 23: leakage-optimum study
- **Date:** 2026-12-30 (owner chose the figure, the 0.25 K step and the reporting of H2; drafted with AI assistance). Rules written before the run.
- **Scope:** spec Day 24 (SPEC §2 item 4, §16 H2): total power against `T_fws_set`. New: `scripts/run_leakage_optimum.py`, `config/leakage_optimum.json`, `tests/test_leakage_optimum.py`. Not changed: the solver, its tolerances, every default, MATLAB and every equation.
- **Seen before the rules.** A print-only preview (solver, load 0.9, 1 K then 0.25 K steps, nothing written) showed an interior optimum near 21.5, 31.25 and 40.75 °C at 10, 20 and 30 °C outside, with the chiller off and fans balancing leakage, and no optimum inside the chip limit at 40 °C. The rules below were written after seeing it.
- **Stretch S1 is deferred** (owner) until after the app and the clean-clone test: SPEC §3 allows stretch work only after the core Definition of Done.
- **Rules:**
  1. **Sweep:** `T_fws_set` 15–45 °C (the sampling box) in 0.25 K steps; `T_amb` 0–45 °C in 5 K steps; u = 0.9 (training mean) and 0.6 (D27). Policy B's flows (`s_tcs` 0.76, `V_fws_frac` 1.0); the other inputs are `golden_rack_inputs`.
  2. **Leakage cases:** the default and β = 0 (no feedback) at all 20 conditions; D29's four variants (β 0.01 and 0.03, f_leak 0.05 and 0.20) at 20 and 30 °C outside, u = 0.9. A failed solve stops the run.
  3. **Two results per curve, kept apart.** The **optimum** is the lowest total power on the grid; it is **interior** only if it is at neither bound. The **best allowed setting** is the lowest total power among points that meet C1, C2 and C4–C7; where it differs from the optimum it is a limit, not an optimum. C3 is not applied: settings above 40 °C need water class W45.
  4. **Also reported:** the number of local minima of each curve and the set-point range within 0.1 % of the lowest total power.
  5. **H2 is judged in three parts:** (a) an interior optimum exists; (b) it moves to the upper bound at β = 0; (c) the cooling part (pumps, fans, chiller) that falls fastest at the optimum, by central difference, is the chiller.
  6. Nothing is tuned after the result, whatever it is.
- **Result** (2026-12-30; `reports/leakage_optimum_v1.csv`, one row per case; `reports/leakage_optimum_curves_v1.csv`, the 2 420 default-leakage points; `reports/figures/leakage_optimum.png`). 48 curves, 5 808 solves, none failed. MATLAB solved the four plotted curves (484 rows) again: worst scaled error 5.9e-14. The changed-leakage cases are Python only, because the MATLAB batch uses the default config. First run on an uncommitted tree; run again on the clean tree at commit `918a815`, with both CSVs and the figure byte for byte unchanged. A test solves three stored optima again.
  - **H2 (a), an interior optimum exists: holds in mild weather.** 12 of the 20 default cases have it inside the 15–45 °C sweep: outdoor air 5 to 30 °C at u = 0.9 and 10 to 35 °C at u = 0.6. Colder, the lowest point of the sweep is its 15 °C bound; hotter, its 45 °C bound, and at u = 0.9 the chip limit stops at 41.75 °C first (T_j_max 89.84 °C). That setting is a limit, not an optimum.
  - **Checked after the run** (review; print-only, not in the CSVs, the rules unchanged): beyond the sweep the other 8 cases also have a lowest point, about 9 to 12 K above the outdoor air (u = 0.9: 12 °C water at 0 °C air, 45.75 at 35, 50.5 at 40, 55.5 at 45; u = 0.6: 9.75 at 0, 14.75 at 5, 48.75 at 40, 53.75 at 45). So the optimum does not vanish outside mild weather: it leaves the range studied, and at u = 0.9 it also breaks C2 (0 °C) or C1 (35 °C and above). The 12 of 20 count depends on the sweep range. The flat band of u = 0.6 at 35 °C is cut by the 45 °C bound (42.75 to 45.5, 2.75 K, beyond it).
  - **H2 (b), leakage causes it: holds.** With β = 0 the lowest point is at 45 °C in all 20 cases.
  - **H2 (c), leakage rises as chiller power falls: does not hold.** At all 12 interior optima the chiller is already off, and the cooling part falling fastest is the fans.
  - **Verdict: an interior optimum exists in mild weather, but fans balance leakage there, not the chiller as SPEC's H2 says.**
  - At u = 0.9 the optimum is 21.5, 31.25 and 40.75 °C at 10, 20 and 30 °C outside. The curves are flat: total power stays within 0.1 % of the lowest over 2.75 to 4 K in the default interior cases (the leakage variants go up to 7.75 K). 40.75 and 41.75 °C are above the W40 limit and need class W45.
  - **Leakage check** (u = 0.9, optimum in °C; D29's four variants, one parameter at a time):

    | Outdoor air | default | β 0.01 | β 0.03 | f_leak 0.05 | f_leak 0.20 |
    |---|---|---|---|---|---|
    | 20 °C | 31.25 | 31.75 | 28.75 | 35.25 | 30.25 |
    | 30 °C | 40.75 | 41.5 | 37.75 | 44.75 † | 40.0 |

    † T_j_max 92.0 °C, over C1; the best allowed setting is 42.75 °C. At β = 0.03 and 30 °C the curve has a second, shallower local minimum at 34.75 °C (chiller still trimming), 57 W above the lowest; it is the only curve of the 48 with two.
  - **Fixed flows are not the cause:** in the stored V-OPT grid (pump speed and facility flow also free, D40) 9 of 20 conditions have their lowest total power at an interior set point, all 9 with the chiller off.
  - **Limits:** one model, one rack, steady state. Fan power (2.5 % of rated heat at full speed, ∝ speed³) and the leakage values are assumed, not measured; they set where the optimum lies.

## D43 — Day 24: the Streamlit app
- **Date:** 2026-12-31 (owner chose the chip-temperature ranges, the reuse of the README drawing and "ready to host, the owner deploys", and set seven further requirements; drafted with AI assistance).
- **Scope:** spec Day 25 (SPEC §2 item 5, §13). New: `app/streamlit_app.py`, `app/requirements.txt`, `src/dcct/viz/twin.py` (the drawing code moved out of `scripts/plot_readme_figures.py`, whose SVGs are unchanged byte for byte), `scripts/check_app.py`, `tests/test_app.py`, a CI job `app`. Not changed: the solver, its tolerances, every default, MATLAB and every equation.
- **What the page shows:**
  1. **The solver gives the numbers.** The surrogate draws the power curve and searches inside Optimize. An optimized setting is shown only when `verified_optimum` returns `verified`, with the sentence that it holds at the default model parameters only. Otherwise the page says that no allowed setting was found (example: W17, 10 % load, −10 °C, 70 % humidity, where C2 is missed by 0.016 K).
  2. **The "uncertainty band" of SPEC §13** is one bar per D27 input, that input alone at either end of its range, plus the surrogate's margin (±0.003 K) as a number. It is not a confidence interval, and several inputs together can be worse; the page says both. A sentence names the inputs that take the chip past 90 °C, or, if it is already past, those that push it higher.
  3. **C2 uses the slider's humidity** (the violations of `solver_check`). The GPU topology is set on the optimizer's `Condition`, not in the config, which would resize the pump.
  4. **Optimize does not move the sliders,** so rounding cannot push a setting that sits on a limit over it. The result is dropped when any input changes.
  5. **A failed solve does not stop the app:** a message for the main point, "no steady state" for a range end.
- **Display settings** (not model inputs): the start is load 0.9, 20 °C outside, 50 % humidity and policy B's settings; the curve has 121 points; an input that moves the chip by 0.05 K or less gets no bar; each solve cache keeps 64 entries.
- **Hosting:** `app/requirements.txt` pins the model sidecar's versions and, on Linux, the CPU-only torch wheel (the default wheel brings CUDA). `pymoo` moved from the `app` extra to a `pareto` extra: the app does not use it. Python 3.11 has to be chosen when deploying.
- **CI job `app`:** installs only `app/requirements.txt`, fails on any nvidia or cuda package, starts the real server, runs the page and one Optimize, and fails above Streamlit's published 2.7 GB (February 2024).
- **Measured on the owner's Windows PC:** a slider change shows in under 1 s; Optimize takes 2 s at the starting point and 9 s where no setting passes; the server peaks at 443 MB after an Optimize. The Linux figure comes from CI.
- **Fixed after the browser check:** black chart markers invisible on the dark theme; the limit warning's wording for a chip already past 90 °C; chart legends squeezing the plots on a phone.
- **Fixed after the code review:** the power curve left out C3 and called set points above the water class limit "within limits".
- **Limitations:** hosting is untested until it is deployed; the memory figure covers one visitor; the drawing is small on a phone (the same numbers are listed under it); the free host puts an unvisited app to sleep, so the README keeps its static figures.

## D44 — The app's 3D model, the physics page and the new README figure
- **Date:** 2026-12-31 (owner asked for a more realistic, interactive app, a separate page that explains the physics step by step, and a new README figure with the same information; owner chose "only what is modelled" and a dark, copper and ice palette; drafted with AI assistance).
- **Not changed:** the solver, its tolerances, the optimizer, every default, equation and stored result. Failure messages and the "default model parameters only" warning are kept.
- **One 3D model, three uses:** the Live twin page, the How it works page and the README figure. `src/dcct/viz/scene.py` collects the numbers from one `solve_rack` result; the browser only draws them.
- **What is drawn:** the 18 trays with 4 GPUs and 2 CPUs each, cold plates, manifolds, the heat exchanger, both pumps, the chiller and the dry cooler. Parts the model does not have (switch trays, power shelves, a vendor's design) are left out.
- **Illustrative geometry:** the cold plate's channels, fins, base and port bore come from `config/reference_rack.json`. All other shapes, sizes and pipe routes are illustrative and carry no physics. Pipe colour follows the solved temperature; the motion of the water and of the dry cooler's fans follows the solved flows and fan speed, slowed down (`SLOW`, `FAN_TURNS_PER_S` in `rack_scene.js`). The chiller's fan only shows whether it runs.
- **One value is computed for display only:** the air temperature after the dry cooler, `T_amb + Q_dc / C_air`, with the model's own air capacity rate. It is in no result, limit or optimizer. This value and the display choices are listed in `docs/assumptions.md`.
- **Corrected in the README figure:** the old drawing gave the exchanger's coolant side as cold to hot; the exchanger cools the coolant, so it now reads hot to cold. The numbers are the same.
- **Tools:** three.js 0.188.0 (MIT) and the Archivo font (OFL) are saved in `app/static/` with their licences, so the app loads nothing from another site. There is no new Python dependency and `app/requirements.txt` is unchanged.
- **Rebuilding the parts** (rarely needed; outside the `dcct` environment): `scripts/model3d/cold_plate.py` (build123d), `build_equipment.py` with `meshkit.py` (Blender 5.3), then `pack_images.py` (Pillow).
- **Styling:** Streamlit's own theme settings in `.streamlit/config.toml`. The app adds no CSS to Streamlit's own parts; the two 3D components carry their own styles.
- **Annual results** are now interactive Plotly charts drawn from the stored CSVs. The case order moved from `scripts/plot_policy_results.py` to `src/dcct/annual/comparison.py`, which both use.
- **README figure:** `plot_readme_figures.py --twin` solves the three stored Phoenix hours again and renders them in headless Chrome to an animated WebP, because GitHub does not run scripts in a README. Tests compare its texts and its solved values with the CSV. The rendered pixels themselves are not tested. A still picture is served to readers who turn motion off.
- **Removed:** `src/dcct/viz/twin.py` and `reports/figures/digital_twin.svg` (D41, D43), replaced by the above.
- **Without WebGL** the live page shows a still picture and says so; all numbers stay.
- **Measured on the owner's Windows PC:** 70 to 145 frames per second; Optimize 2 s on a warm server, 10 to 12 s when two visitors press it right after a cold start; peak memory 503 MB (`scripts/check_app.py`).
- **Fixed after the reviews:** the opened plate is the first on its branch and now shows its own temperature when two GPUs are in series; the optimized point is marked on the power curve; a tour that cannot load says so.
- **Limitations:** the 3D pages load about 5 MB the first time; the animated figure is 4.2 MB; the browser views were checked in Chrome only, at 1440 and 390 px width.

## D45 — A simpler README figure, and the cold plate in its own picture
- **Date:** 2026-12-31 (owner found that the D44 figure put too much into one image, above all the cold plate close-up, and approved this split; drafted with AI assistance).
- **Why:** GitHub shows the figure 838 px wide on a desktop and about 325 px on a phone, so its small text was about 11 px and 4 px high.
- **Kept, larger:** the 3D loop, the three hours, five readings (rack power, chiller, outside air, water from and to the rack) and two numbers (hottest chip with its limit, cooling power).
- **Removed from the figure:** the optimizer's three settings, the equations, the parts of the cooling power, the exchanger, pump and fan readings, the date and the marks for the rising air. The app shows the settings, the readings and the physics. The "model estimates" note moved to the caption.
- **New:** `reports/figures/cold_plate.webp`, a still picture of the opened plate in the README's app section, from the same 3D model.
- **Not changed:** the three hours, their stored values and the solver. The animated figure is now 2.7 MB instead of 4.2 MB.

## D46 — The 3D model follows Optimize
- **Date:** 2026-12-31 (owner's request; drafted with AI assistance).
- **Change:** once Optimize returns a verified setting, the Live twin's 3D model shows that setting, with a line under it that says so. It shows the user's own setting again when any input changes.
- **Not changed:** the sliders still do not move (D43 point 4). The headline numbers, limits table and chip-temperature ranges stay at the user's setting, with the optimized values beside them as before. No solver, equation or default.

## D47 — Day 25: two GPUs in series (H4)
- **Date:** 2027-01-01 (owner approved the rules below; drafted with AI assistance). Rules written before the run; no result was previewed.
- **Scope:** SPEC §16 H4, "`gpus_in_series=2` saves pump power but is limited by the downstream GPU's temperature". New: `scripts/run_series_topology.py`, `config/series_topology.json`, `tests/test_series_topology.py`, `reports/series_topology_v1.csv`. Not changed: the solver, its tolerances, every default, MATLAB and every equation.
- **Rules:**
  1. **Sweep:** pump speed `s_tcs` 0.30 to 1.00 in steps of 0.01, load 0.6, 0.9 and 1.0, facility water at 18, 24 and 30 °C, both layouts, 20 °C outside; policy B's facility flow, the other inputs `golden_rack_inputs`. 1 278 solves. The layout is a solver input, so both layouts use the same pump, sized once on one GPU per branch (D15).
  2. **Reference:** one GPU per branch at policy B's pump speed, 0.76. Two in series is compared with it at (i) the same pump speed, (ii) the same flow through each GPU plate, (iii) the same hottest-chip temperature; (ii) and (iii) use the lowest speed of the sweep that reaches the reference value, or report "not reachable". (iv) Each layout is also taken at its own lowest total power inside C1 to C7 (W32).
  3. **H4 is judged in two parts.** (a) "Saves pump power" holds if the pump power is lower at (ii) in all 9 conditions. (b) "Limited by the downstream GPU" holds if the second GPU is the hottest at every solved point, and (iii) needs more pump power than the reference or is not reachable, in all 9. Anything else is reported as the number of conditions in which it holds.
  4. A failed solve counts as not allowed and is reported. Nothing is tuned after the result.
- **Result** (2027-01-01; `reports/series_topology_v1.csv`, six rows per condition). 1 278 solves, none failed. MATLAB solved the same 1 278 rows: worst scaled error 2.2e-12. First run on an uncommitted tree; run again on the clean tree at commit `790a5f4`, with the CSV byte for byte unchanged.
  - **H4 (a), two in series saves pump power: holds, 9 of 9.** At the same flow through each GPU plate, the rack needs 64 to 65 % of the flow and 62 to 64 % less pump power (316 to 328 W less).
  - **H4 (b), the second GPU limits it: holds, 9 of 9.** The second GPU is the hottest at every point. At the same plate flow it runs 4.8 to 8.0 K hotter than the reference, and no speed of the sweep reaches the reference temperature: at full speed it is still 0.6 to 0.8 K hotter.
  - **Total power, not part of the verdict.** At the same plate flow the hotter chips leak more, so total power (IT + cooling) is lower at load 0.6 (by 69 to 90 W) but higher at 0.9 and 1.0 (by 92 to 195 W). With each layout at its own best speed, two in series uses 17 to 41 W more pump power and its hottest chip is 2.3 to 3.2 K hotter, yet its total is lower in 8 of 9 conditions, by 4 to 69 W (under 0.06 %); at load 0.6 and 18 °C water it is 4 W higher.
  - **Limits:** one pump, sized for one GPU per branch; the same plate for both positions; one facility water flow; steady state. The best-speed totals differ by less than the model can be trusted to.

## D48 — Day 25: a wheel that works outside the repository
- **Date:** 2027-01-01 (owner asked for an installable package, a small command and a CI check, with one source of truth and no change to file contents; drafted with AI assistance).
- **Problem:** the built wheel held only `src/dcct`, so outside the repository it found no `config/`, `data/properties/` or `models/`.
- **Decision:** the three folders stay where they are, so MATLAB reads them as before and the recorded hashes hold. `pyproject.toml` maps them into the wheel at `dcct/_files/`, and `REPO_ROOT` (`dcct/physics/config.py`) points there when that folder exists, otherwise at the repository as before. The package list is written by hand; `tests/test_package.py` fails when a folder or file type is missing.
- **Command:** `dcct solve --load … --outdoor …` (`dcct/cli.py`) prints one physics solve at the app's starting settings. Bad input and no steady state give a message and exit code 2.
- **CI job `package`:** builds the wheel, installs it in a new environment with torch 2.16.0 (CPU) and scikit-learn 1.9.1, runs the command outside the checkout, loads the surrogate and predicts one row (`scripts/check_wheel.py`), and keeps the wheel as an artifact.
- **Version** stays 0.1.0 until the clean-clone test passes. No PyPI.
- **Limits:** scripts that download weather, build datasets, call MATLAB or write reports need the repository. The surrogate loads only with the recorded torch and scikit-learn versions (D39), which the package does not pin.

## D49 Day 25: the README tells the project in the order it was built
- **Problem:** the README had every fact but was hard to read: 6,349 words with a 428-word status paragraph.
- **Decision:** key results, then eight sections (problem, physics, data, machine learning, surrogate, optimizer and results, app, limitations), each short, with one figure and one key number. The earlier text is kept in dropdowns under the section it belongs to. The weekly status history was removed on 2027-01-01 (owner), and with it the words "Week 2", "Week 3" and "Week 4" in the dropdowns.
- **Rules:** outside dropdowns, no decision or constraint codes, and each term is explained once. The README does not mention the SPEC anywhere, because readers do not have it (owner); this removed section references, including two notes in Sources (no reference changed).
- **Links:** earlier headings are kept; "Interactive app" and "Limitations" became numbered sections with anchors under the old names. "Validation status" lost its SPEC section number, so its anchor is now `#validation-status`. "Results: policies A, B and C" and "Annual results (policies A and B)" are now subsections of section 6 with the same heading text, so their anchors still work.
- **New figure** `models_tried.svg`: dot plot on a log axis of the validation-row T_j_max MAE of the ten models tried (`scripts/plot_readme_figures.py`, tested against the CSVs).
- **New figure** `cooling_power.svg` replaces `energy_flow_design.png` under "The problem": the four electrical parts of `P_cool_W`, solved from `golden_rack_inputs`, in plain words on a 640-wide canvas so the text stays readable on a phone. The old figure and `scripts/golden_rack.py` are unchanged; the figure moved into section 2's technical details.
- **New figures** `city_temperature.svg` (section 3) and `surrogate_tests.svg` (section 5), 2027-01-01 (owner): dark, 640 wide, readable on a phone. They take the place of `annual_inputs.png` and `surrogate_parity_final.png`, which are unchanged and now sit in those sections' technical details. The first shows the monthly median outdoor temperature; the weather files are not in the repository, so the 36 values are kept in `reports/readme_weather_v1.csv` (`plot_readme_figures.py --data`). The second shows the T_j_max MAE of the four test splits on a log axis, read from `reports/surrogate_test_final_v1.csv`. Both are tested against their CSVs.
- **Polish, 2027-01-01 (owner):** the app link is directly under the description; sentences that a dropdown repeated from the text above it are gone; the codes the dropdowns use are explained once, in section 2; the visible text now says that the 30 °C comparison also holds pump speed and water flow fixed. No result and no source changed.
- **Key results, 2027-01-01 (owner):** a second bullet gives the fall in cooling energy alone, 21 to 54 % (policy C against B, W32, `reports/policy_c_v2.csv`), with its small share of the total and the extra chip energy in Phoenix beside it, so that it is not read as the total saving. The bullet on limits now says "at the assumed leakage values", because the settings were chosen and checked only there (D41). The numbers are tested against the CSV.
- **`.gitignore`, 2027-01-01 (owner):** secret files (`.env`, `.streamlit/secrets.toml`, `*.pem`, `*.key`) are ignored.
- **`docs/validation.md` is final:** rows for H1, H3 and H4 beside H2; SPEC references replaced by what they stood for, because readers reach the page from the README. No check, number or status changed.
- **Badges (owner):** the tools the project uses, with logos where the badge service has one. The CI badge is a fixed "completed" label in place of the live workflow status, and still links to the runs; it will not change if a later run fails.

## D50 The How it works page: no temperature scale, no sideways scrollbar
- **Date:** 2027-01-01 (owner; drafted with AI assistance).
- **Scale removed (owner):** the vertical "Heat is at" temperature scale at the right of the page, with the shading behind it, is gone. The labels on the model and the text of each step already give the temperatures; the labels can now use the width the scale took.
- **Scrollbar:** on a wide window Chrome reserved a 10 px sideways scrollbar on this page only, although the content was no wider than the window. The page now sets `overflow-x: hidden` on Streamlit's scrolling element while it is shown, and clears it on leaving. The cause is assumed to be the full-bleed width set by the page; only the effect of the fix was measured.
