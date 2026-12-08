# dc-coldplate-twin

Physics-based digital twin + ML surrogate + risk-aware optimizer for direct-to-chip liquid cooling of an AI rack.

**Status: Week 1, Day 3.** Single cold plate (E1–E10) and the GPU leakage coupling (closed-form runaway test + bracketed Brent solve) are implemented in MATLAB and Python. The full README (hero figure, key numbers, validation table) is written in Week 4.

## Quick start
```bash
conda activate dcct
pip install -e ".[dev]"
python scripts/make_property_tables.py
pytest
ruff check .
```

See `SPEC.md` (local only) for the project specification and `docs/` for decisions, assumptions and physics derivations.

## Limitations
- **Junction temperature and GPU power are conservative: two biases stack, and leakage feedback amplifies them.** Leakage (§5.3) is evaluated at the peak junction temperature, which already includes two upward biases:
  - **Lee spreading (E7).** Lee et al.'s closed form for the centre spreading resistance is 31 % above the exact axisymmetric series at the golden case (R_base 0.011795 vs 0.009024 K/W). It stays at or above the exact value over ε = 0.3–0.9 and base thickness 1–4 mm (`tests/test_spreading_exact.py`).
  - **Co-located hot spot (E9).** The spreading peak and the coolant outlet temperature are added as if they were at the same point.

  Because leakage grows with that peak temperature, both biases also raise P_gpu, which raises T_j a little further. At the golden case (T_in 35 °C, u = 1), relative to an exact-spreading, mid-length-coolant estimate:

  | Bias | T_j | Leakage |
  |---|---|---|
  | Lee spreading | +4.2 K (3.9 K before feedback) | about +10 W |
  | Co-located hot spot | +5.7 K | +14 W |
  | Together | +9.8 K | +23 W |

  The combined effect is slightly less than 4.2 + 5.7 K because the leakage feedback makes T_j convex in R_total.

  Plate-size and base-thickness sweeps are biased toward small plates and thin bases. A finite-element check is deferred to V14 (stretch S5). See `docs/decisions.md` D12 and `docs/physics.md` §5.3.
- **Plate-curve comparison (V10) uses vendor data.** The reference points (0.031 / 0.017 / 0.012 °C/W at 0.3 / 1.5 / 3 L/min) are MSI's, from a sponsored StorageReview article with undisclosed reference definitions. They are a plausibility check, not a calibration (`docs/validation.md`).

## Sources
- Zapater, M. et al., DATE 2013: empirical exponential leakage model (§5.3).
- Lee, S., Song, S., Au, V., Moran, K.P. (1995): spreading resistance (E7).
- Beeler, B. (14 Sep 2026) — "MSI XpertStation WS300 thermals: why a 1300 W GB300 does not throttle on a desk", *StorageReview*, <https://www.storagereview.com/review/msi-xpertstation-ws300-thermals-why-a-1300w-gb300-does-not-throttle-on-a-desk>. Data from MSI; article sponsored by MSI. Used for the V10 plate-curve comparison.
