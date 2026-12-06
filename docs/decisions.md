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
