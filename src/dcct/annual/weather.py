"""Hourly outdoor weather and room humidity for the annual simulation (SPEC §12; decisions.md D28).

Weather is the Open-Meteo historical archive with the ERA5 model pinned, requested in local
STANDARD time (fixed ``Etc/GMT±n`` zone, no DST) so every site has exactly one row per hour of the
year. The files are cached in ``data/weather/`` (gitignored) with a provenance sidecar.

Room humidity (ASSUMED, D28) enters only C2 (SPEC §5.8), a closed-form check, so there are two
scenarios and neither needs the dataset's RH range. ``uncontrolled`` (primary): the room dew point
is the outdoor dew point, no clip. ``controlled``: the relative humidity at ``room.T_room_C`` is
capped at ``room.RH_room_max``. Both use the C2 Magnus constants (``constraints.magnus_a``,
``constraints.magnus_b_C``). The room RH can exceed 1 when the outdoor dew point is above the room
temperature; C2 must then be evaluated from the dew point, not from ``RH_room``.
"""

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from dcct.physics.config import REPO_ROOT
from dcct.physics.constraints import dew_point

ANNUAL_CONFIG = REPO_ROOT / "config" / "annual.json"
WEATHER_DIR = REPO_ROOT / "data" / "weather"
T_PLAUSIBLE_C = (-60.0, 60.0)  # outside this the download is corrupt, not extreme weather
TIME_FORMAT = "%Y-%m-%d %H:%M"
RAW_COLUMNS = ["time_local", "time_utc", "T_amb", "RH_amb"]


def csv_path(site: str, cfg: dict, directory: Path = WEATHER_DIR) -> Path:
    """Cache file of one site: ``<site>_<year>.csv`` (sidecar: same name, ``.json``)."""
    return directory / f"{site}_{cfg['year']}.csv"


def build_url(site: str, cfg: dict) -> str:
    """Archive API request for one site-year (hourly T and RH, pinned model and time zone).

    Args:
        site: key of ``cfg["sites"]``.
        cfg: ``config/annual.json``.

    Returns:
        The request URL; query values are percent-encoded (the ``+`` in ``Etc/GMT+7`` must not
        become a space).
    """
    s, w, year = cfg["sites"][site], cfg["weather"], cfg["year"]
    query = {"latitude": s["latitude"], "longitude": s["longitude"],
             "start_date": f"{year}-01-01", "end_date": f"{year}-12-31",
             "hourly": ",".join(w["hourly"]), "models": w["model"], "timezone": s["timezone"]}
    return f"{w['endpoint']}?{urllib.parse.urlencode(query)}"


def fetch_weather(url: str, timeout_s: float) -> dict:
    """One GET of the archive API.

    Args:
        url: from ``build_url``.
        timeout_s: socket timeout [s].

    Returns:
        Parsed JSON payload.

    Raises:
        RuntimeError: HTTP error, network error, or an Open-Meteo ``"error": true`` body.
    """
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as err:
        raise RuntimeError(f"weather request failed: HTTP {err.code}: "
                           f"{err.read().decode(errors='replace')[:300]}") from err
    except urllib.error.URLError as err:
        raise RuntimeError(f"weather request failed: {err.reason}") from err
    if payload.get("error"):
        raise RuntimeError(f"Open-Meteo error: {payload.get('reason')}")
    return payload


def parse_open_meteo(payload: dict) -> pd.DataFrame:
    """Hourly table from an archive payload.

    Args:
        payload: JSON with ``utc_offset_seconds`` [s] and ``hourly`` (``time`` in local time,
            ``temperature_2m`` [°C], ``relative_humidity_2m`` [%]).

    Returns:
        DataFrame ``time_local`` and ``time_utc`` (naive datetimes; UTC = local − offset),
        ``T_amb`` [°C] and ``RH_amb`` [-] (percent ÷ 100).

    Raises:
        ValueError: a required field is missing or the hourly arrays differ in length.
    """
    try:
        hourly, offset_s = payload["hourly"], payload["utc_offset_seconds"]
        time, T, RH = (hourly[k] for k in ("time", "temperature_2m", "relative_humidity_2m"))
    except KeyError as err:
        raise ValueError(f"weather payload lacks {err}") from err
    if not len(time) == len(T) == len(RH):
        raise ValueError(f"weather payload arrays differ in length: {len(time)}, {len(T)}, "
                         f"{len(RH)}")
    local = pd.to_datetime(pd.Series(time), format="%Y-%m-%dT%H:%M")
    return pd.DataFrame({
        "time_local": local, "time_utc": local - pd.Timedelta(seconds=offset_s),
        "T_amb": pd.to_numeric(pd.Series(T), errors="coerce"),
        "RH_amb": pd.to_numeric(pd.Series(RH), errors="coerce") / 100.0})


def validate_weather(df: pd.DataFrame, utc_offset_s: int, site: str, cfg: dict) -> None:
    """Refuse a site-year that is not exactly one clean row per local-standard-time hour.

    Checks (each raises ``ValueError`` naming the first offending row): the hours are
    ``<year>-01-01 00:00`` … ``12-31 23:00`` with no gap, duplicate or reorder; the returned UTC
    offset equals the site's ``expected_utc_offset_s``; ``time_utc`` = local − offset; no NaN;
    0 < RH_amb <= 1 (percent mistaken for a fraction fails here); T_amb within ±60 °C.

    Args:
        df: from ``parse_open_meteo``.
        utc_offset_s: ``utc_offset_seconds`` the API returned [s].
        site: key of ``cfg["sites"]``.
        cfg: ``config/annual.json``.
    """
    expected = pd.date_range(f"{cfg['year']}-01-01", f"{cfg['year']}-12-31 23:00", freq="h")
    want_offset = cfg["sites"][site]["expected_utc_offset_s"]
    if utc_offset_s != want_offset:
        raise ValueError(f"{site}: API UTC offset {utc_offset_s} s, expected {want_offset} s "
                         f"({cfg['sites'][site]['timezone']}; Etc/GMT signs are inverted)")
    if len(df) != len(expected):
        raise ValueError(f"{site}: {len(df)} rows, expected {len(expected)}")
    bad = np.flatnonzero(df["time_local"].to_numpy() != expected.to_numpy())
    if bad.size:
        raise ValueError(f"{site}: hour sequence breaks at row {bad[0]} "
                         f"(got {df['time_local'].iloc[bad[0]]}, expected {expected[bad[0]]}); "
                         f"{bad.size} rows differ")
    if not (df["time_utc"] == df["time_local"] - pd.Timedelta(seconds=utc_offset_s)).all():
        raise ValueError(f"{site}: time_utc is not local time minus the UTC offset")
    nan_rows = np.flatnonzero(df[["T_amb", "RH_amb"]].isna().any(axis=1).to_numpy())
    if nan_rows.size:
        raise ValueError(f"{site}: {nan_rows.size} rows with missing values, first at row "
                         f"{nan_rows[0]} ({df['time_local'].iloc[nan_rows[0]]})")
    rh_bad = np.flatnonzero(~((df["RH_amb"] > 0) & (df["RH_amb"] <= 1)).to_numpy())
    if rh_bad.size:
        raise ValueError(f"{site}: RH_amb outside (0, 1] in {rh_bad.size} rows, first at row "
                         f"{rh_bad[0]}: {df['RH_amb'].iloc[rh_bad[0]]}")
    t_bad = np.flatnonzero(~df["T_amb"].between(*T_PLAUSIBLE_C).to_numpy())
    if t_bad.size:
        raise ValueError(f"{site}: T_amb outside {T_PLAUSIBLE_C} °C in {t_bad.size} rows, first "
                         f"at row {t_bad[0]}: {df['T_amb'].iloc[t_bad[0]]}")


def room_humidity(T_amb_C: np.ndarray, RH_amb: np.ndarray, rack_cfg: dict) -> dict[str, np.ndarray]:
    """Room dew point and relative humidity of the two humidity scenarios (ASSUMED, D28; C2).

    Outdoor dew point T_d from ``dew_point`` (the C2 Magnus formula). The room at
    ``room.T_room_C`` = T_r keeps that dew point, so ln RH_r = a·T_d/(b + T_d) − a·T_r/(b + T_r)
    (the inverse of C2's γ = ln RH + a·T/(b + T)). ``uncontrolled``: T_d and RH_r as they are, RH_r
    possibly above 1. ``controlled``: RH_r capped at ``room.RH_room_max``, the dew point with it.

    Args:
        T_amb_C: outdoor dry bulb [°C].
        RH_amb: outdoor relative humidity [-], in (0, 1].
        rack_cfg: ``reference_rack.json`` (``constraints`` Magnus constants, ``room``).

    Returns:
        dict of arrays: ``T_dew_C`` and ``RH_room_raw`` [°C, -] (uncontrolled; RH_room_raw > 1
        means the room dew point is above the room temperature) and ``T_dew_controlled_C`` and
        ``RH_room_controlled`` [°C, -] (controlled; RH_room_controlled is valid input to
        ``solve_rack``).
    """
    a, b = rack_cfg["constraints"]["magnus_a"], rack_cfg["constraints"]["magnus_b_C"]
    room = rack_cfg["room"]
    T_dew_C = np.array([dew_point(t, rh, rack_cfg) for t, rh in zip(T_amb_C, RH_amb, strict=True)])
    RH_raw = np.exp(a * T_dew_C / (b + T_dew_C) - a * room["T_room_C"] / (b + room["T_room_C"]))
    T_dew_cap_C = dew_point(room["T_room_C"], room["RH_room_max"], rack_cfg)
    return {"T_dew_C": T_dew_C, "RH_room_raw": RH_raw,
            "T_dew_controlled_C": np.minimum(T_dew_C, T_dew_cap_C),
            "RH_room_controlled": np.minimum(RH_raw, room["RH_room_max"])}


def sha256_file(path: Path) -> str:
    """SHA-256 of a file's bytes (hex)."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download_weather(site: str, cfg: dict, directory: Path = WEATHER_DIR,
                     force: bool = False) -> str:
    """Fetch, validate and cache one site-year with its provenance sidecar.

    The sidecar (``<site>_<year>.json``) holds the exact request URL, the model, the requested
    coordinates, the grid cell (latitude, longitude, elevation) the API returned, the UTC offset,
    the download time (UTC) and the SHA-256 of the CSV. Nothing is written if validation fails.

    Args:
        site: key of ``cfg["sites"]``.
        cfg: ``config/annual.json``.
        directory: cache folder.
        force: download again even if the CSV exists.

    Returns:
        ``"cached"`` if the CSV existed and ``force`` is False, else ``"downloaded"``.

    Raises:
        RuntimeError: request failure. ValueError: validation failure (``validate_weather``).
    """
    path = csv_path(site, cfg, directory)
    if path.exists() and not force:
        return "cached"
    url = build_url(site, cfg)
    payload = fetch_weather(url, cfg["weather"]["timeout_s"])
    df = parse_open_meteo(payload)
    validate_weather(df, payload["utc_offset_seconds"], site, cfg)
    directory.mkdir(parents=True, exist_ok=True)
    path.write_bytes(df[RAW_COLUMNS].to_csv(index=False, lineterminator="\n",
                                            date_format=TIME_FORMAT).encode())
    s = cfg["sites"][site]
    sidecar = {"site": site, "request_url": url, "model": cfg["weather"]["model"],
               "requested_latitude": s["latitude"], "requested_longitude": s["longitude"],
               "grid_latitude": payload["latitude"], "grid_longitude": payload["longitude"],
               "grid_elevation_m": payload.get("elevation"), "timezone": s["timezone"],
               "utc_offset_seconds": payload["utc_offset_seconds"], "rows": len(df),
               "download_date_utc": datetime.now(UTC).isoformat(timespec="seconds"),
               "csv_sha256": sha256_file(path)}
    path.with_suffix(".json").write_text(json.dumps(sidecar, indent=2) + "\n")
    return "downloaded"


def load_weather(site: str, cfg: dict, rack_cfg: dict, directory: Path = WEATHER_DIR
                 ) -> pd.DataFrame:
    """Cached site-year with the two room-humidity scenarios added (hash- and shape-checked).

    Args:
        site: key of ``cfg["sites"]``.
        cfg: ``config/annual.json``.
        rack_cfg: ``reference_rack.json``.
        directory: cache folder.

    Returns:
        DataFrame ``time_local``, ``time_utc``, ``T_amb`` [°C], ``RH_amb`` [-], the
        ``room_humidity`` columns (``T_dew_C``, ``RH_room_raw``, ``T_dew_controlled_C``,
        ``RH_room_controlled``) and ``RH_capped`` (bool: the controlled scenario caps this hour).

    Raises:
        FileNotFoundError: not downloaded (run ``scripts/download_weather.py``).
        ValueError: the CSV does not match its sidecar's SHA-256, or fails ``validate_weather``.
    """
    path = csv_path(site, cfg, directory)
    if not path.exists():
        raise FileNotFoundError(f"{path} missing: run python scripts/download_weather.py")
    sidecar = json.loads(path.with_suffix(".json").read_text())
    if sha256_file(path) != sidecar["csv_sha256"]:
        raise ValueError(f"{path.name}: SHA-256 differs from its sidecar (file was modified)")
    df = pd.read_csv(path, parse_dates=["time_local", "time_utc"], date_format=TIME_FORMAT)
    validate_weather(df, sidecar["utc_offset_seconds"], site, cfg)
    for name, values in room_humidity(df["T_amb"].to_numpy(), df["RH_amb"].to_numpy(),
                                      rack_cfg).items():
        df[name] = values
    df["RH_capped"] = df["RH_room_raw"] > rack_cfg["room"]["RH_room_max"]
    return df


def range_summary(df: pd.DataFrame, cfg: dict) -> dict:
    """Per-site statistics and the hours outside the dataset range (D28).

    Args:
        df: from ``load_weather``.
        cfg: ``config/annual.json`` (``range_check``).

    Returns:
        dict: ``T_min_C``, ``T_mean_C``, ``T_max_C`` [°C]; ``hours_T_below_range`` and
        ``hours_T_above_range`` [h] (T_amb outside the dataset range); ``hours_T_above_hot`` [h]
        (> ``T_hot_threshold_C``); ``hours_RH_capped`` [h] (controlled scenario caps RH_room);
        ``hours_room_dew_above_room_T`` [h] (uncontrolled RH_room_raw > 1); ``T_dew_max_C`` [°C].
        T_amb outside the range is surrogate extrapolation in Week 4; RH_room is not a surrogate
        input (D28).
    """
    rc = cfg["range_check"]
    T = df["T_amb"]
    return {"T_min_C": float(T.min()), "T_mean_C": float(T.mean()), "T_max_C": float(T.max()),
            "hours_T_below_range": int((T < rc["T_amb_min_C"]).sum()),
            "hours_T_above_range": int((T > rc["T_amb_max_C"]).sum()),
            "hours_T_above_hot": int((T > rc["T_hot_threshold_C"]).sum()),
            "hours_RH_capped": int(df["RH_capped"].sum()),
            "hours_room_dew_above_room_T": int((df["RH_room_raw"] > 1).sum()),
            "T_dew_max_C": float(df["T_dew_C"].max())}


def hour_of_day(df: pd.DataFrame) -> np.ndarray:
    """Local-standard-time hour of day (0–23) of every row, for the workload profile."""
    return df["time_local"].dt.hour.to_numpy()

