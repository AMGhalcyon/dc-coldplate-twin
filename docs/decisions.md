# Decisions log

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
- **Decision:** all libraries listed in SPEC §14 are declared, but split into `dependencies` (numpy, scipy, pandas, pyarrow, CoolProp, matplotlib), `[ml]` (scikit-learn, xgboost, torch, optuna, SALib, shap), `[app]` (plotly, streamlit, pymoo) and `[dev]` (pytest, pytest-cov, hypothesis, ruff).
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
