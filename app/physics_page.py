"""The "How it works" page: the physics of the twin, step by step in 3D (decisions.md D44)."""

import streamlit as st

import web3d
from dcct.annual.weather import ANNUAL_CONFIG
from dcct.physics.config import load_config
from dcct.viz.scene import story_values


@st.cache_data
def values() -> dict:
    """``story_values`` at the live page's starting point."""
    cfg, policy = load_config(), load_config(ANNUAL_CONFIG)["policies"]
    limits = cfg["constraints"]
    return story_values({
        "u": 0.9, "T_amb": 20.0, "RH_room": 0.5, "s_tcs": policy["s_tcs"],
        "T_fws_set": limits["w_class_limits_C"][limits["w_class"]] + policy["B_offset_K"],
        "V_fws_frac": policy["V_fws_frac"], "R_tim_Kcm2W": cfg["plate"]["R_tim_Kcm2W"],
        "phi_UA": cfg["cdu"]["phi_UA"], "gpus_in_series": 1}, cfg)


def show() -> None:
    if not web3d.story(values()):
        st.error("The tour could not load. Please reload the page.")
    st.caption("Model estimates for an illustrative 120 kW rack, not measurements. The cold plate "
               "is drawn to the model's dimensions; the size and look of everything else are "
               "illustrative. Coolant and fans are drawn slower than they run.")
