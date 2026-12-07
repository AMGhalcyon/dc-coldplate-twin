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
