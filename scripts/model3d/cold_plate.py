"""CAD model of one cold plate for the app's 3D scene (decisions.md D44).

    cad run scripts/model3d/cold_plate.py      # text-to-cad with build123d, not in the dcct env

Channels, fins, base, lid footprint and port bore come from ``config/reference_rack.json``. The
plenums, seal, cover, screws, fittings and chip package are illustrative: the physics lumps them
into ``K_plate`` and ``R_jc``. Millimetres, z up, the base's underside at z = 0, channels along x.
"""

import json
from pathlib import Path

import build123d as bd
from cad import model

CONFIG = Path(__file__).resolve().parents[2] / "config" / "reference_rack.json"
PLENUM, RIM, COVER_T, SCREW_D = 7.0, 8.0, 4.0, 3.0  # illustrative [mm]


def plate_mm() -> dict:
    """The ``plate`` block of the config, lengths in mm."""
    plate = json.loads(CONFIG.read_text(encoding="utf-8"))["plate"]
    return {key[:-2]: value * 1e3 for key, value in plate.items() if key.endswith("_m")}


def outline(p: dict) -> tuple[float, float]:
    """Length and width of the base: channels, a plenum at each end and the rim."""
    return p["L"] + 2 * (PLENUM + RIM), p["W"] + 2 * RIM


def screw_places(p: dict) -> list[tuple[float, float]]:
    length, width = outline(p)
    x, y = length / 2 - 3.6, width / 2 - 3.6
    return (
        [(sx * x, sy * y) for sx in (-1, 1) for sy in (-1, 1)]
        + [(0, -y), (0, y)]
        + [(sx * x, sy * p["W"] / 4) for sx in (-1, 1) for sy in (-1, 1)]
    )


def seal_path(p: dict) -> bd.Wire:
    """Centre line of the O-ring, on the rim just outside the pocket; the ring's radius is 0.6."""
    z = p["t_b"] + p["H_c"] - 0.6
    return (bd.Pos(0, 0, z) * bd.RectangleRounded(p["L"] + 2 * PLENUM + 3, p["W"] + 3, 3.5)).wire()


def block(length: float, width: float, height: float, radius: float, z: float) -> bd.Part:
    """A slab with rounded vertical corners, its underside at ``z``."""
    return bd.Pos(0, 0, z) * bd.extrude(bd.RectangleRounded(length, width, radius), height)


def base_body(p: dict) -> bd.Part:
    """Copper base: a pocket that leaves the fins standing, screw holes and a seal groove."""
    length, width = outline(p)
    pitch, count = p["w_c"] + p["w_f"], round(p["W"] / (p["w_c"] + p["w_f"]))
    top = p["t_b"] + p["H_c"]
    body = block(length, width, top, 4, 0)
    body -= block(p["L"] + 2 * PLENUM, p["W"], p["H_c"], 2, p["t_b"])
    fins = [
        bd.Pos(0, -p["W"] / 2 + (i + 0.5) * pitch, p["t_b"] + p["H_c"] / 2)
        * bd.Box(p["L"], p["w_f"], p["H_c"])
        for i in range(count)
    ]
    body -= [bd.Pos(x, y, top / 2) * bd.Cylinder(SCREW_D / 2, top) for x, y in screw_places(p)]
    path = seal_path(p)
    body -= bd.sweep(bd.Plane(path @ 0, z_dir=path % 0) * bd.Rectangle(1.5, 1.2), path=path)
    outer = body.edges().filter_by(bd.GeomType.LINE).group_by(bd.Axis.Z)[-1]
    body = bd.chamfer(outer.sort_by(bd.SortBy.LENGTH)[-4:], 0.4)
    whole = bd.Compound(children=[body, *fins])
    whole.label, whole.color = "base", "#c8784a"
    return whole


def cover_body(p: dict) -> bd.Part:
    """Nickel-plated cover with a counterbored hole for every screw and two bosses for the ports."""
    length, width = outline(p)
    z = p["t_b"] + p["H_c"]
    body = block(length, width, COVER_T, 4, z)
    body = bd.chamfer(body.faces().sort_by(bd.Axis.Z)[-1].edges(), 0.5)
    for side in (-1, 1):
        x = side * (p["L"] / 2 + PLENUM / 2)
        body += bd.Pos(x, 0, z + COVER_T + 0.75) * bd.Cylinder(6.5, 1.5)
        body -= bd.Pos(x, 0, z + COVER_T) * bd.Cylinder(p["d_port"] / 2, 4 * COVER_T)
    for x, y in screw_places(p):
        body -= bd.Pos(x, y, z + COVER_T - 0.8) * bd.Cylinder(2.9, 1.7)
    body.label, body.color = "cover", "#c9ccca"
    return body


def fittings_body(p: dict) -> bd.Part:
    """A low barbed elbow on each port, bored to ``d_port_m``; low enough for a 1U tray."""
    z = p["t_b"] + p["H_c"] + COVER_T + 1.5
    bore, axis = p["d_port"] / 2, z + 5
    parts = []
    for side in (-1, 1):
        x = side * (p["L"] / 2 + PLENUM / 2)
        body = bd.Pos(x, 0, z) * bd.extrude(bd.RegularPolygon(6.2, 6), 2)
        block_ = bd.Pos(x, 0, axis + 0.2) * bd.Box(10, 10, 9.6)
        body += bd.chamfer(block_.edges(), 0.7)
        body += bd.Pos(x + side * 9, 0, axis) * bd.Rot(0, 90, 0) * bd.Cylinder(bore + 0.8, 10)
        for i in range(2):
            wide, slim = bore + 1.6, bore + 0.8
            low, high = (wide, slim) if side > 0 else (slim, wide)
            body += (
                bd.Pos(x + side * (8.6 + 3.2 * i), 0, axis)
                * bd.Rot(0, 90, 0)
                * bd.Cone(low, high, 2.4)
            )
        body -= bd.Pos(x, 0, (z + axis) / 2) * bd.Cylinder(bore, axis - z)
        body -= bd.Pos(x + side * 8, 0, axis) * bd.Rot(0, 90, 0) * bd.Cylinder(bore, 16)
        parts.append(body)
    whole = bd.Compound(children=parts)
    whole.label, whole.color = "fittings", "#dfe1de"
    return whole


def screws_body(p: dict) -> bd.Part:
    """M3 socket-head screws."""
    z = p["t_b"] + p["H_c"] + COVER_T
    screws = []
    for x, y in screw_places(p):
        head = bd.Pos(x, y, z + 0.1) * bd.Cylinder(2.7, 2.6)
        head = bd.chamfer(head.edges().sort_by(bd.Axis.Z)[-1:], 0.35)
        head -= bd.Pos(x, y, z + 0.4) * bd.extrude(bd.RegularPolygon(1.4, 6), 3)
        screws.append(head)
    whole = bd.Compound(children=screws)
    whole.label, whole.color = "screws", "#2b2e2f"
    return whole


def seal_body(p: dict) -> bd.Part:
    """The O-ring in its groove, just touching the cover."""
    path = seal_path(p)
    ring = bd.sweep(bd.Plane(path @ 0, z_dir=path % 0) * bd.Circle(0.6), path=path)
    ring.label, ring.color = "seal", "#141617"
    return ring


def package_body(p: dict) -> bd.Part:
    """Chip package under the plate; the lid has the heat source's 40 x 40 mm footprint."""
    size = p["A_src_W"]
    substrate = block(58, 58, 1.4, 1, -4.2)
    substrate.label, substrate.color = "substrate", "#16302a"
    die = bd.Pos(0, 0, -2.4) * bd.Box(0.72 * size, 0.66 * size, 0.8)
    die.label, die.color = "die", "#2a2d35"
    lid = block(size, p["A_src_L"], 1.9, 1.2, -2.0)
    lid = bd.chamfer(lid.faces().sort_by(bd.Axis.Z)[-1].edges(), 0.3)
    lid.label, lid.color = "lid", "#dfe1de"
    paste = block(size - 1, p["A_src_L"] - 1, 0.1, 1, -0.1)
    paste.label, paste.color = "paste", "#9a9d9e"
    return bd.Compound(label="package", children=[substrate, die, lid, paste])


@model
def cold_plate():
    p = plate_mm()
    whole = bd.Compound(
        label="cold_plate",
        children=[
            package_body(p),
            base_body(p),
            seal_body(p),
            cover_body(p),
            fittings_body(p),
            screws_body(p),
        ],
    )
    fins = [s for s in whole.children[1].solids()][1:]
    assert len(fins) == 120, len(fins)  # E1's channel count at the default plate
    return whole


if __name__ == "__main__":
    cold_plate()
