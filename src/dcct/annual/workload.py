"""Hourly GPU-utilisation profiles for the annual simulation (SPEC §12; decisions.md D28).

``training``: u ~ N(0.9, 0.05), i.i.d. per hour, clipped. ``inference``: a diurnal cosine between
``u_min`` and ``u_max`` peaking at ``peak_hour`` (local standard time) plus i.i.d. normal noise,
clipped. Seeds are fixed in ``config/annual.json``; the two profiles use different random streams.
"""

import numpy as np

PROFILES = ("training", "inference")
HOURS_PER_DAY = 24


def inference_shape(hour_of_day: np.ndarray, cfg: dict) -> np.ndarray:
    """Noise-free diurnal utilisation: mid + amp·cos(2π (h − peak_hour)/24).

    Args:
        hour_of_day: local standard hour, 0–23 (may be fractional) [h].
        cfg: ``config/annual.json`` (``workload.inference``: ``u_min``, ``u_max``, ``peak_hour``).

    Returns:
        u [-]; maximum ``u_max`` at ``peak_hour``, minimum ``u_min`` twelve hours later.
    """
    w = cfg["workload"]["inference"]
    mid, amp = (w["u_max"] + w["u_min"]) / 2, (w["u_max"] - w["u_min"]) / 2
    return mid + amp * np.cos(2 * np.pi * (np.asarray(hour_of_day) - w["peak_hour"])
                              / HOURS_PER_DAY)


def workload_profile(name: str, hour_of_day: np.ndarray, cfg: dict) -> np.ndarray:
    """Hourly GPU utilisation u [-] of one profile (SPEC §12).

    Args:
        name: ``"training"`` or ``"inference"``.
        hour_of_day: local standard hour of each row, 0–23 [h]; its length sets the profile's.
        cfg: ``config/annual.json`` (``workload``: ``seed`` and the profile's parameters).

    Returns:
        u [-], one value per row, within the profile's clip range. The same seed gives the same
        array.

    Raises:
        ValueError: unknown profile name.
    """
    if name not in PROFILES:
        raise ValueError(f"workload_profile: name must be one of {PROFILES}, got {name!r}")
    w = cfg["workload"]
    hours = np.asarray(hour_of_day)
    rng = np.random.default_rng([w["seed"], PROFILES.index(name)])
    if name == "training":
        p = w["training"]
        u = rng.normal(p["mean"], p["sd"], size=hours.shape)
    else:
        p = w["inference"]
        u = inference_shape(hours, cfg) + rng.normal(0.0, p["noise_sd"], size=hours.shape)
    return np.clip(u, *p["clip"])
