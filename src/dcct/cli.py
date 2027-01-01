"""The ``dcct`` command (decisions.md D48): one solve of the rack from a terminal.

    dcct solve --load 0.9 --outdoor 20

Physics model only, at the app's starting settings: policy B's water set point and flows
(``config/annual.json``) and the reference rack's room humidity, paste resistance, fouling and
plate layout (``config/reference_rack.json``).
"""

import argparse

from dcct.annual.weather import ANNUAL_CONFIG
from dcct.physics.config import load_config
from dcct.physics.solve_rack import solve_rack

# constraint flags of SPEC §5.8, in words
LIMITS = {"C1": "chip temperature", "C2": "condensation (dew point)", "C3": "water class",
          "C4": "coolant return temperature", "C5": "pipe velocity", "C6": "laminar flow",
          "C7": "pump speed range"}
W_PER_KW = 1000.0


def settings(u: float, T_amb: float, cfg: dict) -> dict:
    """``solve_rack`` inputs at the app's starting settings.

    Args:
        u: GPU utilisation [-].
        T_amb: outdoor dry bulb [°C].
        cfg: full config.

    Returns:
        dict of ``solve_rack`` inputs [units as ``solve_rack``].
    """
    policy = load_config(ANNUAL_CONFIG)["policies"]
    limit_C = cfg["constraints"]["w_class_limits_C"][cfg["constraints"]["w_class"]]
    return {"u": u, "T_amb": T_amb, "RH_room": cfg["golden_rack_inputs"]["RH_room"],
            "T_fws_set": limit_C + policy["B_offset_K"], "s_tcs": policy["s_tcs"],
            "V_fws_frac": policy["V_fws_frac"], "R_tim_Kcm2W": cfg["plate"]["R_tim_Kcm2W"],
            "phi_UA": cfg["cdu"]["phi_UA"], "gpus_in_series": cfg["gpus_in_series"]}


def report(inputs: dict, out: dict, cfg: dict) -> str:
    """The main results of one solve as text.

    Args:
        inputs: ``solve_rack`` inputs [units as ``solve_rack``].
        out: its outputs [°C, W, L/min].
        cfg: full config.
    """
    limit_C = cfg["T_j_lim_C"] - cfg["constraints"]["T_j_margin_K"]
    broken = [name for flag, name in LIMITS.items() if out[flag]]
    chiller = "on" if out["W_chiller_W"] > 0 else "off"
    return "\n".join([
        f"One rack at {100 * inputs['u']:.0f} % GPU load, {inputs['T_amb']:g} °C outside "
        f"({inputs['T_fws_set']:g} °C facility water, pump speed {inputs['s_tcs']:g})",
        f"Hottest chip    {out['T_j_max']:.1f} °C (limit {limit_C:g} °C)",
        f"IT power        {out['P_IT_W'] / W_PER_KW:.2f} kW",
        f"Cooling power   {out['P_cool_W'] / W_PER_KW:.2f} kW (chiller {chiller})",
        f"Total power     {out['P_total_W'] / W_PER_KW:.2f} kW",
        f"Facility water  {out['T_fws_sup']:.1f} °C in, {out['T_fws_ret']:.1f} °C out",
        f"Chip coolant    {out['T_tcs_sup']:.1f} °C in, {out['T_tcs_ret']:.1f} °C out",
        f"Broken limits: {', '.join(broken)}." if broken else "Every limit is met.",
        "Physics model estimates, not measurements."])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dcct", description="Digital twin of a liquid-cooled "
                                                              "AI rack (physics model).")
    commands = parser.add_subparsers(dest="command", required=True)
    solve = commands.add_parser("solve", help="solve one operating point and print the results")
    solve.add_argument("--load", type=float, required=True, help="GPU load, 0 to 1")
    solve.add_argument("--outdoor", type=float, required=True, help="outdoor air in °C")
    args = parser.parse_args(argv)
    cfg = load_config()
    inputs = settings(args.load, args.outdoor, cfg)
    try:
        out = solve_rack(inputs, cfg)
    except (ValueError, RuntimeError) as err:  # bad input, or no steady state
        solve.error(str(err))
    print(report(inputs, out, cfg))
    return 0
