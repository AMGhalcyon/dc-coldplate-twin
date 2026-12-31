"""Numbers for the app's 3D pages (decisions.md D44): the solver's results, picked and regrouped.

The one value computed here is ``T_air_out``. ``story_values`` calls the physics functions again at
the solved point, because ``solve_rack`` does not return what happens inside one cold plate.
"""

from dcct.physics.branch_thermal import branch_thermal
from dcct.physics.config import load_config
from dcct.physics.drycooler import size_drycooler
from dcct.physics.hydraulics import LPM_PER_M3S, system_dp
from dcct.physics.leakage import leakage
from dcct.physics.plate_thermal import plate_thermal
from dcct.physics.props import props, props_mean
from dcct.physics.solve_rack import solve_rack

SCENE_KEYS = ("T_j_max", "T_tcs_sup", "T_tcs_ret", "T_fws_sup", "T_fws_ret", "V_tcs_lpm",
              "V_fws_lpm", "s_tcs", "s_fws", "s_fan", "W_pump_tcs_W", "W_pump_fws_W", "W_fan_W",
              "W_chiller_W", "P_IT_W", "P_cool_W", "Q_cdu_W", "Q_dc_W", "Q_trim_W")
# Display choices, listed in docs/assumptions.md
HOT_DAY_C = 35.0  # outdoor air for the chiller's step
WATER_STEPS_C = (18.0, 24.0, 30.0)  # water set points compared in the last step
STATE_PASSES = 40  # plate temperatures settle in about 10


def scene_data(out: dict, inputs: dict, cfg: dict) -> dict:
    """What the 3D scene shows for one solved point.

    Args:
        out: ``solve_rack`` outputs.
        inputs: its inputs (``T_amb`` [°C], ``gpus_in_series`` [-]).
        cfg: full config (``plate``, ``T_j_lim_C``, dry cooler design).

    Returns:
        dict: ``SCENE_KEYS`` with the solver's units, ``T_j_first`` [°C] (the first GPU on its
        branch, whose plate the scene opens), ``T_amb`` and ``T_air_out`` [°C] (air leaving
        the coil: T_amb + Q_dc/C_air, the balance behind SPEC §5.6), ``T_limit`` [°C], ``plate``.
    """
    C_air_WK = size_drycooler(cfg)["C_air_rated_WK"] * out["s_fan"]
    rise_K = out["Q_dc_W"] / C_air_WK if C_air_WK else 0.0
    return {key: float(out[key]) for key in SCENE_KEYS} | {
        "T_j_first": float(out["T_j_C"][0]),
        "T_amb": float(inputs["T_amb"]), "T_air_out": inputs["T_amb"] + rise_K,
        "T_limit": cfg["T_j_lim_C"] - cfg["constraints"]["T_j_margin_K"],
        "gpus_in_series": int(inputs["gpus_in_series"]),
        "plate": {key: cfg["plate"][key] for key in
                  ("W_m", "L_m", "w_c_m", "w_f_m", "H_c_m", "t_b_m", "A_src_W_m")}}


def _plate_state(out: dict, inputs: dict, cfg: dict) -> tuple[dict, dict, dict]:
    """The first GPU's plate, its leakage and the flow split at the solved point (§5.4, §6)."""
    name, V_m3s = cfg["hydraulics"]["tcs_fluid"], out["V_tcs_lpm"] / LPM_PER_M3S
    T_sup_C, rho_sup = out["T_tcs_sup"], props(name, out["T_tcs_sup"])["rho"]
    ends = {"gpu": [out["T_tcs_ret"]] * cfg["gpus_in_series"],
            "cpu": [out["T_tcs_ret"]] * cfg["cpus_per_tray"]}
    for _ in range(STATE_PASSES):
        fluids = {kind: [props_mean(name, a, b) for a, b in
                         zip([T_sup_C, *T_C[:-1]], T_C, strict=True)] for kind, T_C in ends.items()}
        fluids |= {"sup": props(name, T_sup_C),
                   "tcs": props(name, (T_sup_C + out["T_tcs_ret"]) / 2)}
        split = system_dp(V_m3s, cfg, fluids)
        ends = {kind: branch_thermal(
            T_sup_C, split[f"V_{kind}_branch_m3s"] * (rho_sup / fluids[kind][0]["rho"]),
            len(ends[kind]), kind, inputs["u"], cfg, fluids[kind])["T_out_C"] for kind in ends}
    fluid = fluids["gpu"][0]
    plate = plate_thermal(cfg["plate"], fluid,
                          split["V_gpu_branch_m3s"] * (rho_sup / fluid["rho"]))
    chip = leakage(T_sup_C, plate["R_total_KW"], inputs["u"], cfg["gpu_tdp_W"], cfg["leakage"])
    return plate, chip, split


def story_values(inputs: dict, cfg: dict | None = None) -> dict:
    """Every number on the "How it works" page, solved at ``inputs``.

    Args:
        inputs: ``solve_rack`` inputs with one GPU per branch.
        cfg: full config; the default file if omitted.

    Returns:
        dict: ``scene`` (see ``scene_data``), ``chip`` (§5.3), ``plate`` (E1 to E10), ``steps`` (the
        five temperature steps of E9 [K]), ``flow`` (§5.4), ``cdu`` (§5.5), ``cooler`` and
        ``hot_day`` (§5.6), ``loop`` (§6) and ``trade`` (three water set points).
    """
    cfg = cfg or load_config()
    out = solve_rack(inputs, cfg)
    plate, chip, split = _plate_state(out, inputs, cfg)
    hot = solve_rack(inputs | {"T_amb": HOT_DAY_C}, cfg)
    trade = [solve_rack(inputs | {"T_fws_set": T_C}, cfg) for T_C in WATER_STEPS_C]
    return {
        "scene": scene_data(out, inputs, cfg), "u": inputs["u"],
        "chip": {key: chip[key] for key in ("P_gpu_W", "P_leak_W", "T_j_C", "feedback_gain")}
        | {"tdp_W": cfg["gpu_tdp_W"]},
        "plate": {key: plate[key] for key in
                  ("N_ch", "v_ms", "Re", "Nu", "h_Wm2K", "eta_fin", "dp_plate_Pa")}
        | {"Re_max": cfg["plate"]["Re_laminar_max"]},
        "steps": {key: chip["P_gpu_W"] * plate[f"R_{key}_KW"]
                  for key in ("jc", "TIM", "base", "conv", "cal")},
        "flow": {"dp_kPa": out["dp_tcs_kPa"], "gpu_lpm": split["V_gpu_branch_m3s"] * LPM_PER_M3S,
                 "cpu_lpm": split["V_cpu_branch_m3s"] * LPM_PER_M3S,
                 "plates": cfg["n_trays"] * (cfg["gpus_per_tray"] + cfg["cpus_per_tray"])},
        "cdu": {"eps": out["eps_cdu"]},
        "cooler": {"W_rated_W": size_drycooler(cfg)["W_fan_rated_W"], "mode": out["mode"]},
        "hot_day": {"T_amb": HOT_DAY_C} | {key: hot[key] for key in
                                           ("Q_trim_W", "Q_dc_W", "COP", "W_chiller_W", "mode")},
        "loop": {"residuals_K": out["residual_history_K"], "iterations": out["iterations"],
                 "plant_W": out["energy_residuals_W"]["plant_W"]},
        "trade": [{"T_fws_set": T_C} | {key: r[key] for key in
                                        ("P_IT_W", "P_cool_W", "P_total_W", "T_j_max")}
                  for T_C, r in zip(WATER_STEPS_C, trade, strict=True)],
    }
