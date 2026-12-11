# dc-coldplate-twin

Physics-based digital twin + ML surrogate + risk-aware optimizer for direct-to-chip liquid cooling of an AI rack.

**Status: Week 1, Day 4.** Single cold plate (E1–E10), the GPU leakage coupling (closed-form runaway test + bracketed Brent solve), the TCS hydraulics (component Δp, tray flow split with series plates, pump sizing, affinity-law operating point), and the FWS pump (closed-form speed, D17) are implemented in MATLAB and Python. The full README (hero figure, key numbers, validation table) is written in Week 4.

## Quick start
```bash
conda activate dcct
pip install -e ".[dev]"
python scripts/make_property_tables.py
pytest
ruff check .
python scripts/v6_cross_check.py   # V6 MATLAB-vs-Python check: needs the MATLAB Engine, ~15 min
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
- **Pump power is optimistic at low speed and low load.**
  - Pump efficiency follows the affinity laws (η depends on V̇/s only), so there is no low-speed efficiency loss. Sârbu & Borza's correction would add about 1.5 % W at s = 0.76 and 7.4 % at s = 0.3.
  - η_mot = 0.80 is a rated-load value held constant. The drive alone drops to 0.92 at 50 % load (0.77 combined); motor part-load is not in the sources, so the real value is lower still.
  - See `docs/decisions.md` D18.
- **Dry-cooler coil freezing is not modelled.** At cold ambient and low load the bypass holds T_fws_sup at its setpoint while the water through the coil can leave below 0 °C. `solve_rack` reports that coil outlet (`T_coil_out_C`) and sets `coil_freeze_risk`; it does not stop the run. Real units use glycol in the dry-cooler circuit or drain it down (`docs/decisions.md` D20).
- **The golden rack needs a small chiller trim.** The dry cooler is sized for exactly 120 kW, but the solved load including pump heat is 120.86 kW, so the design point runs in `partial` mode with a 301 W trim (16 W electrical) (D20).
- **Fan speed is not traded against the chiller.** Only at full fan does the dispatch compare "full fan plus trim" with "chiller alone" and take the cheaper (D22), which keeps cooling power continuous there. At very low load the partial window vanishes and the switch from free cooling to chiller-only drops P_cool in a step (−1.3 kW at u = 0). The reason is the Carnot-fraction chiller COP, which is optimistic at low lift.
- **Faster TCS pumping can raise T_j at low load, and the model probably overstates this.** Q_other (8.4 kW) is added to the TCS return with no flow of its own (SPEC §4 lumping), so the loop's heat per unit flow exceeds a GPU's. When the CDU is also water-side limited, T_j_max has a minimum in s_tcs instead of falling all the way (`docs/physics.md` §6, `docs/decisions.md` D23).

## Sources
- Shah, R.K., London, A.L. (1978). *Laminar Flow Forced Convection in Ducts*. Advances in Heat Transfer, Suppl. 1. Academic Press. doi:10.1016/C2013-0-06152-X. Rectangular-duct f·Re, Nu_H1 and Hagenbach factor (E3, E10).
- Hausen, H. (1943). Darstellung des Wärmeüberganges in Rohren durch verallgemeinerte Potenzbeziehungen. *Z. VDI Beiheft Verfahrenstechnik* 4, 91–98. Thermal-entry correction (E4).
- Lee, P.-S., Garimella, S.V. (2006). Thermally developing flow and heat transfer in rectangular microchannels of different aspect ratios. *Int. J. Heat Mass Transfer* 49(17–18), 3060–3067. doi:10.1016/j.ijheatmasstransfer.2006.02.011. Upgrade option for E4.
- Lee, S., Song, S., Au, V., Moran, K.P. (1995). Constriction/spreading resistance model for electronics packaging. *Proc. ASME/JSME Thermal Engineering Joint Conference*, Maui, Vol. 4, 199–206. Spreading resistance (E7).
- Song, S., Lee, S., Au, V. (1994). Closed-form equation for thermal constriction/spreading resistances with variable resistance boundary condition. *Proc. IEPS Conference*, Atlanta, 111–121. Exact axisymmetric series (test oracle).
- Yovanovich, M.M., Culham, J.R., Teertstra, P. (1998). Analytical modeling of spreading resistance in flux tubes, half spaces, and compound disks. *IEEE Trans. CPMT-A* 21(1), 168–176. doi:10.1109/95.679046. Exact axisymmetric series (test oracle).
- Zapater, M., Ayala, J.L., Moya, J.M., Vaidyanathan, K., Gross, K., Coskun, A.K. (2013). Leakage and temperature aware server control for improving energy efficiency in data centers. *Proc. DATE 2013*, 266–269. doi:10.7873/DATE.2013.067. Exponential leakage form, adapted (§5.3).
- Bell, I.H., Wronski, J., Quoilin, S., Lemort, V. (2014). Pure and pseudo-pure fluid thermophysical property evaluation and the open-source thermophysical property library CoolProp. *Ind. Eng. Chem. Res.* 53(6), 2498–2508. doi:10.1021/ie4033999. Fluid property tables.
- Open Compute Project (2023). *OCP OAI System Liquid Cooling Guidelines*, 3 Mar 2023 update, §1.3 (1.25–2.0 L/min/kW, PG25 basis). <https://www.opencompute.org/documents/oai-system-liquid-cooling-guidelines-in-ocp-template-mar-3-2023-update-pdf>. Design flow ratio.
- IEC 60034-30-1:2014. *Rotating electrical machines – Part 30-1: Efficiency classes of line operated AC motors (IE code)* (IE3, 4-pole, 1.1 kW: 84.1 %). Read in its reproduction as Table 1 of ABB technical note 9AKK107319 EN 05-2018, <https://library.e.abb.com/public/db64d153e3c346938e18916e66fb1d0d/9AKK107319%20EN%2005-2018_20848_ABB_Technical_note_IEC_60034_30_1.pdf>; the standard itself was not consulted (its IE3 50 Hz table is Table 7 in the 2025 edition). Edition 2.0 (2025-12) lists no change to the IE3 tables; the 84.1 % row was not checked in either edition. Motor efficiency in η_mot (D18). Found by web search; not indexed by OpenAlex or alphaXiv.
- ASHRAE TC 9.9 liquid-cooling classes W17/W27/W32/W40/W45/W+ (5th-edition *Thermal Guidelines for Data Processing Environments* naming; the number is the maximum facility water supply temperature in °C). C3 limits (`constraints.w_class_limits_C`). **Checked only against secondary sources**: Upsite Technologies, "Major changes to ASHRAE's fifth edition of Thermal Guidelines, part 3: liquid cooling chapter updates", <https://www.upsite.com/blog/major-changes-to-ashraes-fifth-edition-of-thermal-guidelines-part-3-liquid-cooling-chapter-updates/>; ACHR News, "ASHRAE creates five categories for liquid-cooled datacom environments", <https://www.achrnews.com/articles/157208-ashrae-creates-five-categories-for-liquidcooled-datacom-environments-params-article-95132> (2011 W1–W5 ranges). The ASHRAE text itself was not read. Found by web search; not indexed by OpenAlex or alphaXiv.
- U.S. Department of Energy, Advanced Manufacturing Office (Nov 2012). *Adjustable Speed Drive Part-Load Efficiency*, Motor Systems Tip Sheet #11, DOE/GO-102012-3730, Table 1 (source Saftronics, Inc.). <https://www.energy.gov/sites/prod/files/2014/04/f15/motor_tip_sheet11.pdf>. VFD efficiency in η_mot (D18). Found by web search; not indexed by OpenAlex or alphaXiv.
- Sârbu, I., Borza, I. (1998). Energetic optimization of water pumping in distribution systems. *Periodica Polytechnica Mechanical Engineering*, 42(2), pp. 141–152. OpenAlex W2540507611. Low-speed pump-efficiency correction, which was declined and is cited only to size the limitation (D18). <https://pp.bme.hu/me/article/view/5462> (URL from OpenAlex). Eq. (8), η₂ = 1 − (1 − η₁)(n₁/n₂)^0.1, checked against the original (OCR text layer). Review C's form uses η₁ = eta_max = 0.65.
- Hydraulic Institute. ANSI/HI 9.6.3, *Rotodynamic Pumps – Guideline for Operating Regions*. The 70–120 % of BEP preferred operating region is taken from secondary web pages found by search: Wilo ("the Hydraulic Institute typically defines the POR as the flow rates between 70 to 120 percent of the BEP flow rate"); Pumps & Systems, "Pump Selection: Understanding Manufacturer Family Performance Charts, Part 1" (Feb 2026); WaterWorld (see decisions.md D18 Sources). Title and the 70–120 % statement checked 2026-12-08 in search excerpts; full articles and the standard not read.
- Pumps & Systems. Article at <https://www.pumpsandsystems.com/defining-optimal-centrifugal-pump-selection-operation> (title not shown on the fetched page): "target selections at around 85% of BEP". Basis for the V_BEP plausible range 1.0–1.25 × V_sp (assumptions.md). Found by web search; not indexed by OpenAlex or alphaXiv. Used only as a plausibility check for V_BEP (D18 item 5). Not indexed by OpenAlex or alphaXiv.
- Beeler, B. (14 Sep 2026) — "MSI XpertStation WS300 thermals: why a 1300 W GB300 does not throttle on a desk", *StorageReview*, <https://www.storagereview.com/review/msi-xpertstation-ws300-thermals-why-a-1300w-gb300-does-not-throttle-on-a-desk>. Data from MSI; article sponsored by MSI. Used for the V10 plate-curve comparison.
