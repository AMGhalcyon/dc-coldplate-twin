"""Equipment of the app's 3D scene, built and shaded in Blender (decisions.md D44).

    blender --background --factory-startup --python scripts/model3d/build_equipment.py -- OUT_DIR

Writes ``OUT_DIR/equipment.glb`` and one ambient-occlusion image per asset (soft contact shadow,
baked with Cycles). Only parts of the physics model are built; their sizes are illustrative, except
the tray, GPU and CPU counts. Axes and units: see meshkit.py. The cold plate is CAD (cold_plate.py).
"""

import math
import sys
from pathlib import Path

import bmesh
import bpy

sys.path.insert(0, str(Path(__file__).parent))

from meshkit import (  # noqa: E402
    FLAT,
    Asset,
    box,
    cyl,
    holed_sheet,
    lathe,
    prism,
    ring,
    rounded,
    torus,
    tube,
)

# the same numbers as in app/static/rack_model.js
TRAYS, PITCH, TRAY_Y, OPEN_TRAY = 18, 0.0445, 0.44, 11
RACK_X, SLIDE = -1.78, 0.56
GPU = [(0.115, 0.23), (-0.115, 0.23), (-0.115, 0.09), (0.115, 0.09)]
CPU = [(-0.115, -0.07), (0.115, -0.07)]
ROWS = [TRAY_Y + (i + 0.5) * PITCH for i in range(TRAYS)]
TOP = TRAY_Y + TRAYS * PITCH + 0.05
AO_SAMPLES, AO_REACH_M = 160, 0.45


def sheet_with_holes(w: float, d: float, holes: list, t: float) -> bmesh.types.BMesh:
    """A flat x-z sheet, ``t`` thick, with round holes (x, z, radius)."""
    b = bmesh.new()
    loops = [[(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]]
    loops += [[(x + c, z + s) for c, s in ring(72, r)] for x, z, r in holes]
    edges = []
    for points in loops:
        verts = [b.verts.new((x, 0, z)) for x, z in points]
        edges += [b.edges.new((v, verts[(k + 1) % len(verts)])) for k, v in enumerate(verts)]
    bmesh.ops.triangle_fill(b, use_beauty=True, use_dissolve=False, edges=edges)
    for x, z, r in holes:
        inside = [
            f
            for f in b.faces
            if math.hypot(f.calc_center_median().x - x, f.calc_center_median().z - z) < r * 0.98
            and all(math.hypot(v.co.x - x, v.co.z - z) < r * 1.001 for v in f.verts)
        ]
        bmesh.ops.delete(b, geom=inside, context="FACES_ONLY")
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    top = bmesh.ops.extrude_face_region(b, geom=b.faces[:])["geom"]
    bmesh.ops.translate(
        b, vec=(0, t, 0), verts=[g for g in top if isinstance(g, bmesh.types.BMVert)]
    )
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    return b


# --- the rack -----------------------------------------------------------------------------------


def rack() -> Asset:
    a = Asset("rack")
    for z, turn in ((0.425, 0.0), (-0.465, math.pi)):  # punched mounting flanges, front and back
        for x in (-0.375, 0.375):
            a.add(
                "powder",
                holed_sheet(1, TRAYS * 3, (0.042, PITCH / 3), (0.0095, 0.0095), 0.0025),
                (x, TRAY_Y + TRAYS * PITCH / 2, z),
                (0, turn, 0),
            )
            a.add(
                "powder",
                box(0.042, TRAY_Y - 0.05, 0.003, 0.0008),
                (x, (TRAY_Y + 0.05) / 2, z - math.copysign(0.0015, z)),
            )
    for x in (-0.395, 0.395):  # folded sides of the posts
        for z in (-0.44, 0.40):
            a.add("powder", box(0.003, TOP - 0.05, 0.05, 0.0008), (x, TOP / 2 + 0.025, z))
            a.add(
                "powder",
                box(0.04, TOP - 0.05, 0.003, 0.0008),
                (x - math.copysign(0.02, x), TOP / 2 + 0.025, z - math.copysign(0.024, z)),
            )
    for y in (0.075, TRAY_Y - 0.03, TOP):
        for z in (-0.44, 0.40):
            a.add("powder", box(0.79, 0.045, 0.05, 0.003), (0, y, z))
        for x in (-0.375, 0.375):
            a.add("powder", box(0.042, 0.045, 0.80, 0.003), (x, y, -0.02))
    for x in (-0.33, 0.33):  # shelf rails the trays slide on
        a.add_many(
            "sheet",
            box(0.09, 0.0016, 0.80, 0.0004),
            [((x * 0.88, y - 0.0215, -0.01), (0, 0, 0)) for y in ROWS],
        )
        a.add_many(
            "sheet",
            box(0.0016, 0.022, 0.80, 0.0004),
            [((x, y - 0.011, -0.01), (0, 0, 0)) for y in ROWS],
        )
    a.add("powder", box(0.79, 0.006, 0.9, 0.002), (0, TOP + 0.0255, -0.02))
    a.add("powder", box(0.75, 0.004, 0.86, 0.001), (0, 0.1, -0.02))
    a.add_many(
        "plastic",
        box(0.05, 0.0012, 0.006, 0.0005),  # roof slots
        [
            ((x, TOP + 0.0288, z), (0, 0, 0))
            for x in (-0.24, -0.16, -0.08, 0, 0.08, 0.16, 0.24)
            for z in [-0.36 + 0.03 * k for k in range(9)]
        ],
    )
    bolts = [(x, y, 0.4262) for x in (-0.375, 0.375) for y in (0.075, TRAY_Y - 0.03, TOP)]
    a.add_many("polished", cyl(0.0065, 0.004, 6, 0.0006), [(p, (FLAT, 0, 0)) for p in bolts])
    corners = [(x, z) for x in (-0.35, 0.35) for z in (-0.4, 0.36)]
    a.add_many(
        "steel", cyl(0.024, 0.01, 32, 0.002), [((x, 0.006, z), (0, 0, 0)) for x, z in corners]
    )
    a.add_many("steel", cyl(0.007, 0.05, 16), [((x, 0.032, z), (0, 0, 0)) for x, z in corners])
    a.add_many(
        "polished", cyl(0.012, 0.008, 6, 0.001), [((x, 0.046, z), (0, 0, 0)) for x, z in corners]
    )
    return a


def tray_face(a: Asset) -> None:
    """Front of a tray, centred on its height: folded bezel, grille, handles, screws, levers."""
    z = 0.408
    for y in (-0.0186, 0.0186):
        a.add("powder", box(0.5, 0.0035, 0.018, 0.001), (0, y, z))
    a.add_many(
        "powder",
        box(0.054, 0.037, 0.012, 0.0012),
        [((s * 0.223, 0, z), (0, 0, 0)) for s in (-1, 1)],
    )
    a.add_many(
        "powder",
        box(0.036, 0.037, 0.010, 0.0012),
        [((s * 0.115, 0, z), (0, 0, 0)) for s in (-1, 1)],
    )
    a.add("plastic", box(0.40, 0.035, 0.002, 0), (0, 0, z - 0.006))
    a.add("vent", box(0.39, 0.034, 0.0012, 0), (0, 0, z + 0.001))
    grip = [(-0.024, 0, 0), (-0.024, 0, 0.019), (0.024, 0, 0.019), (0.024, 0, 0)]
    a.add_many(
        "steel",
        tube(rounded(grip, 0.008, 5), 0.0032, 12),
        [((s * 0.115, 0, z + 0.004), (0, 0, 0)) for s in (-1, 1)],
    )
    feet = [((s * 0.115 + t * 0.024, 0, z + 0.006), (FLAT, 0, 0)) for s in (-1, 1) for t in (-1, 1)]
    a.add_many("steel", cyl(0.0052, 0.003, 18, 0.0007), feet)
    screws = [s * 0.238 for s in (-1, 1)]
    a.add_many(
        "polished",
        cyl(0.0062, 0.013, 12, 0.0008),
        [((x, 0, z + 0.012), (FLAT, 0, 0)) for x in screws],
    )
    a.add_many(
        "plastic", box(0.0075, 0.0014, 0.002, 0), [((x, 0, z + 0.0186), (0, 0, 0)) for x in screws]
    )
    a.add_many(
        "cabinet",
        box(0.007, 0.030, 0.007, 0.0014),
        [((s * 0.161, 0, z + 0.008), (0, 0, 0)) for s in (-1, 1)],
    )
    a.add("label", box(0.034, 0.0075, 0.0008, 0), (0, 0.0118, z + 0.0022))


def tray_shell() -> Asset:
    """A closed tray, centred on its height; the scene repeats it 17 times."""
    a = Asset("tray_shell")
    a.add("sheet", box(0.5, 0.038, 0.80, 0.0014))
    a.add_many(
        "sheet",
        box(0.11, 0.0007, 0.13, 0.0003),
        [((x, 0.0192, z), (0, 0, 0)) for x in (-0.14, 0, 0.14) for z in (-0.25, 0.05)],
    )
    return a


def tray_front() -> Asset:
    a = Asset("tray_front")
    tray_face(a)
    return a


def coupling() -> Asset:
    """The four hose ends of one tray: valve body, ribbed release sleeve, crimp and colour band."""
    a = Asset("coupling")
    body = [(0, 0), (0.0084, 0), (0.0084, 0.006), (0.0078, 0.0068), (0.0078, 0.009)]
    sleeve = [(0.0078, 0.009), (0.0106, 0.0098)]
    for k in range(5):
        sleeve += [
            (0.0106, 0.0106 + 0.0022 * k),
            (0.0099, 0.0112 + 0.0022 * k),
            (0.0099, 0.012 + 0.0022 * k),
            (0.0106, 0.0126 + 0.0022 * k),
        ]
    sleeve += [(0.0106, 0.0226), (0.0096, 0.0234), (0.0082, 0.0234), (0.0082, 0.028)]
    for side, band in ((-1, "bandCold"), (1, "bandHot")):
        for x, z in ((side * 0.312, 0.4665), (side * 0.196, 0.411)):
            a.add("polished", lathe(body + sleeve, 28), (x, 0, z), (FLAT, 0, 0))
            a.add("polished", cyl(0.0112, 0.0055, 6, 0.0008), (x, 0, z + 0.0028), (FLAT, 0, 0))
            a.add(band, cyl(0.0089, 0.0055, 24, 0.0006), (x, 0, z + 0.031), (FLAT, 0, 0))
    return a


def manifold() -> list[Asset]:
    """Supply and return bars (these turn to glass), and their caps, vents and brackets."""
    bars, caps = Asset("manifold_bars"), Asset("manifold_caps")
    h, y0 = TRAYS * PITCH + 0.05, TRAY_Y + TRAYS * PITCH / 2
    for s in (-1, 1):
        x = s * 0.312
        bars.add("steel", box(0.042, h, 0.042, 0.005, 3), (x, y0, 0.445))
        for y in (y0 - h / 2, y0 + h / 2):
            caps.add("steel", box(0.05, 0.01, 0.05, 0.002), (x, y, 0.445))
            caps.add_many(
                "polished",
                cyl(0.0034, 0.016, 6),
                [
                    ((x + i * 0.019, y, 0.445 + j * 0.019), (0, 0, 0))
                    for i in (-1, 1)
                    for j in (-1, 1)
                ],
            )
        vent = lathe(
            [
                (0, 0),
                (0.011, 0),
                (0.011, 0.01),
                (0.0075, 0.012),
                (0.0075, 0.026),
                (0.0095, 0.028),
                (0.0095, 0.034),
                (0.004, 0.037),
                (0.004, 0.043),
                (0, 0.043),
            ],
            24,
        )
        caps.add("brass", vent, (x, y0 + h / 2 + 0.005, 0.445))
        for y in (TRAY_Y + 0.13, y0, TRAY_Y + TRAYS * PITCH - 0.13):
            caps.add("powder", box(0.05, 0.02, 0.004, 0.001), (s * 0.35, y, 0.4275))
            caps.add("powder", box(0.003, 0.02, 0.03, 0.001), (s * 0.3345, y, 0.437))
    return [bars, caps]


# --- the open tray ------------------------------------------------------------------------------


def module_parts(a: Asset, x: float, z: float, is_gpu: bool) -> None:
    """Carrier board, power stages and small parts around one chip."""
    y = -0.0137
    a.add("module", box(0.134, 0.0014, 0.124, 0.0003), (x, y + 0.0007, z))
    y += 0.0014
    rows = [(s * 0.0505, 9) for s in (-1, 1)]
    for dz, n in rows:
        coils = [
            ((x + (k - (n - 1) / 2) * 0.0118, y + 0.0030, z + dz), (0, 0, 0)) for k in range(n)
        ]
        a.add_many("ferrite", box(0.0096, 0.0060, 0.0092, 0.0008), coils)
        a.add_many(
            "copper",
            box(0.0100, 0.0012, 0.0030, 0.0002),
            [((p[0], y + 0.0008, p[2]), t) for p, t in coils],
        )
        a.add_many(
            "plastic",
            box(0.0058, 0.0011, 0.0046, 0.0002),
            [((p[0], y + 0.0006, z + math.copysign(0.0425, dz)), t) for p, t in coils],
        )
    caps, silver = [], []
    for s in (-1, 1):
        for k in range(22):
            for j in range(2):
                caps.append(
                    (
                        (x + s * (0.0495 + 0.0042 * j), y + 0.0005, z + (k - 10.5) * 0.0033),
                        (0, 0, 0),
                    )
                )
        for k in range(26):
            caps.append(((x + (k - 12.5) * 0.0044, y + 0.0005, z + s * 0.0588), (0, FLAT, 0)))
    a.add_many("ceramic", box(0.0012, 0.0009, 0.0013, 0), caps)
    silver += [
        ((p[0] + 0.0009, p[1], p[2]), t) if t[1] == 0 else ((p[0], p[1], p[2] + 0.0009), t)
        for p, t in caps
    ]
    silver += [
        ((p[0] - 0.0009, p[1], p[2]), t) if t[1] == 0 else ((p[0], p[1], p[2] - 0.0009), t)
        for p, t in caps
    ]
    a.add_many("polished", box(0.0006, 0.00095, 0.0014, 0), silver)
    if is_gpu:
        a.add_many(
            "alloy",
            cyl(0.0033, 0.0062, 20, 0.0005),
            [
                ((x + s * 0.0605, y + 0.0031, z + (k - 2) * 0.017), (0, 0, 0))
                for s in (-1, 1)
                for k in range(5)
            ],
        )
    else:
        a.add_many(
            "plastic",
            box(0.0115, 0.0011, 0.0140, 0.0003),
            [
                ((x + s * 0.0592, y + 0.0006, z + (k - 1.5) * 0.0168), (0, 0, 0))
                for s in (-1, 1)
                for k in range(4)
            ],
        )
    posts = [((x + i * 0.0625, y, z + j * 0.0575), (0, 0, 0)) for i in (-1, 1) for j in (-1, 1)]
    a.add_many("polished", cyl(0.0032, 0.0022, 20, 0.0004), posts)


def tray_open() -> Asset:
    """The tray that slides out: chassis, board and components, without cold plates and tubes."""
    a = Asset("tray_open")
    tray_face(a)
    a.add("sheet", box(0.5, 0.0012, 0.8, 0), (0, -0.0190, 0))
    for s in (-1, 1):
        a.add("sheet", box(0.0012, 0.036, 0.8, 0), (s * 0.2494, -0.001, 0))
        a.add("sheet", box(0.008, 0.0012, 0.8, 0), (s * 0.2460, 0.0170, 0))
        a.add(
            "steel", box(0.0125, 0.0125, 0.46, 0.002), (s * 0.224, 0.0005, 0.110)
        )  # tray manifolds
        a.add_many(
            "powder",
            box(0.018, 0.004, 0.012, 0.0008),
            [((s * 0.224, -0.0076, z), (0, 0, 0)) for z in (-0.09, 0.11, 0.31)],
        )
        link = [
            (s * 0.224, 0.0005, 0.338),
            (s * 0.224, 0.0005, 0.366),
            (s * 0.196, 0.0005, 0.366),
            (s * 0.196, 0.0005, 0.405),
        ]
        a.add("steel", tube(rounded(link, 0.012, 6), 0.0058, 16))
        a.add("polished", cyl(0.0085, 0.008, 6, 0.0008), (s * 0.224, 0.0005, 0.344), (FLAT, 0, 0))
        a.add("polished", cyl(0.0085, 0.008, 6, 0.0008), (s * 0.196, 0.0005, 0.392), (FLAT, 0, 0))
    a.add("sheet", box(0.5, 0.036, 0.0012, 0), (0, -0.001, -0.3994))
    a.add("board", box(0.44, 0.0022, 0.66, 0.0003), (0, -0.0148, 0.01))
    for x, z in GPU:
        module_parts(a, x, z, True)
    for x, z in CPU:
        module_parts(a, x, z, False)
    y = -0.0137
    for k in range(6):  # board-to-board connectors at the back
        x = -0.165 + 0.066 * k
        a.add("plastic", box(0.054, 0.014, 0.022, 0.0010), (x, y + 0.007, -0.286))
        a.add_many(
            "gold",
            box(0.0011, 0.0068, 0.0006, 0),
            [((x + (j - 9.5) * 0.0024, y + 0.0075, -0.2748), (0, 0, 0)) for j in range(20)],
        )
        a.add_many(
            "plastic",
            box(0.0016, 0.0102, 0.0040, 0.0002),
            [((x + (j - 5) * 0.0048, y + 0.0070, -0.2732), (0, 0, 0)) for j in range(11)],
        )
    a.add_many(
        "copper",
        box(0.15, 0.0045, 0.013, 0.0006),
        [((s * 0.095, y + 0.0045, -0.225), (0, 0, 0)) for s in (-1, 1)],
    )
    a.add_many(
        "polished",
        cyl(0.0045, 0.003, 6, 0.0005),
        [((s * 0.095 + t * 0.062, y + 0.008, -0.225), (0, 0, 0)) for s in (-1, 1) for t in (-1, 1)],
    )
    a.add_many(
        "alloy",
        cyl(0.0048, 0.0105, 24, 0.0007),
        [((-0.165 + 0.0125 * k, y + 0.0053, -0.198), (0, 0, 0)) for k in range(27)],
    )
    a.add("sheet", box(0.034, 0.0025, 0.034, 0.0006), (0, y + 0.0030, -0.150))  # management chip
    a.add("plastic", box(0.040, 0.0018, 0.040, 0.0003), (0, y + 0.0009, -0.150))
    a.add_many(
        "alloy",
        box(0.0011, 0.0120, 0.050, 0.0001),
        [((-0.032 + 0.0032 * k, y + 0.0085, 0.160), (0, 0, 0)) for k in range(21)],
    )
    a.add("alloy", box(0.068, 0.0025, 0.050, 0.0004), (0, y + 0.0022, 0.160))
    a.add_many(
        "plastic",
        box(0.0095, 0.0013, 0.0060, 0.0002),
        [
            ((x, y + 0.0008, z), (0, 0, 0))
            for x in (-0.028, -0.010, 0.010, 0.028)
            for z in (0.015, 0.03, 0.045, 0.06, -0.06, -0.075)
        ],
    )
    a.add_many(
        "plastic",
        box(0.019, 0.0090, 0.0085, 0.0008),
        [((x, y + 0.0046, 0.322), (0, 0, 0)) for x in (-0.15, -0.12, -0.04, 0, 0.04, 0.12, 0.15)],
    )
    return a


def exchanger_front() -> Asset:
    """Front plate of the brazed-plate heat exchanger with its four ports, and its bracket."""
    a = Asset("exchanger_front")
    outline = [
        (sx * 0.053 + c, sy * 0.108 + s)
        for (sx, sy), start in (
            ((1, 1), 0),
            ((-1, 1), FLAT),
            ((-1, -1), 2 * FLAT),
            ((1, -1), 3 * FLAT),
        )
        for c, s in [
            (0.012 * math.cos(start + FLAT * k / 5), 0.012 * math.sin(start + FLAT * k / 5))
            for k in range(6)
        ]
    ]
    a.add("steel", prism(outline, 0.006, 0.0012), (0, 0, 0.082))
    for k in range(10):
        for s in (-1, 1):
            a.add(
                "steel",
                box(0.056, 0.0045, 0.004, 0.0016),
                (s * 0.021, -0.066 + 0.0145 * k, 0.0850),
                (0, 0, s * 0.62),
            )
    for x in (-0.038, 0.038):
        for y in (-0.09, 0.09):
            a.add("polished", cyl(0.021, 0.004, 32, 0.0008), (x, y, 0.087), (FLAT, 0, 0))
            a.add("polished", cyl(0.0205, 0.016, 6, 0.0015), (x, y, 0.103), (FLAT, 0, 0))
            a.add("steel", cyl(0.0155, 0.03, 28, 0.001), (x, y, 0.118), (FLAT, 0, 0))
    a.add("powder", box(0.15, 0.004, 0.20, 0.001), (0, -0.124, 0.0))
    a.add("powder", box(0.15, 0.03, 0.004, 0.001), (0, -0.112, 0.0995))
    return a


# --- plant ---------------------------------------------------------------------------------------


def flange_pair(a: Asset, at: tuple, axis: str, r: float = 0.052) -> None:
    """Two bolted flanges with a gasket, around the pipe at ``at``."""
    turn = {"x": (0, 0, FLAT), "y": (0, 0, 0), "z": (FLAT, 0, 0)}[axis]
    way = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis]
    along = lambda d: tuple(p + d * w for p, w in zip(at, way, strict=True))  # noqa: E731
    disc = [
        (0.0288, -0.0065),
        (0.034, -0.011),
        (0.036, -0.0065),
        (r, -0.0065),
        (r, 0.0065),
        (0.0288, 0.0065),
    ]
    a.add("steel", lathe(disc, 48), along(-0.0078), turn)
    a.add("steel", lathe([(p, -q) for p, q in disc][::-1], 48), along(0.0078), turn)
    a.add("plastic", cyl(r * 0.86, 0.0022, 40), at, turn)
    for c, s in ring(8, 0.043, math.pi / 8):
        o = {"x": (0, c, s), "y": (c, 0, s), "z": (c, s, 0)}[axis]
        p = tuple(u + v for u, v in zip(at, o, strict=True))
        a.add("polished", cyl(0.0036, 0.040, 12), p, turn)
        for d in (-0.0175, 0.0175):
            q = tuple(u + d * w for u, w in zip(p, way, strict=True))
            a.add("polished", cyl(0.0068, 0.0052, 6, 0.0006), q, turn)


def pump() -> Asset:
    """An inline circulator: pipe straight through the casing along x, motor on top."""
    a = Asset("pump")
    a.add(
        "casting",
        lathe(
            [
                (0, -0.052),
                (0.034, -0.052),
                (0.040, -0.047),
                (0.060, -0.040),
                (0.078, -0.022),
                (0.082, 0),
                (0.078, 0.022),
                (0.064, 0.036),
                (0.056, 0.040),
                (0.056, 0.046),
                (0.066, 0.047),
                (0.066, 0.056),
                (0, 0.056),
            ],
            56,
        ),
    )
    for s in (-1, 1):  # necks swell into the casing
        neck = [(s * (0.045 + 0.0125 * k), 0, 0) for k in range(8)]
        a.add("casting", tube(neck, [0.050, 0.047, 0.042, 0.037, 0.0335, 0.032, 0.032, 0.032], 32))
        flange_pair(a, (s * 0.138, 0, 0), "x")
    a.add("casting", cyl(0.047, 0.03, 40, 0.002, 0.052), (0, 0.071, 0))
    a.add_many(
        "casting",
        box(0.012, 0.045, 0.016, 0.002),
        [((c, 0.077, s), (0, 0, 0)) for c, s in ring(4, 0.050, math.pi / 4)],
    )
    a.add("casting", cyl(0.066, 0.008, 48, 0.0012), (0, 0.096, 0))
    a.add_many(
        "polished",
        cyl(0.0056, 0.006, 6, 0.0006),
        [((c, 0.059, s), (0, 0, 0)) for c, s in ring(8, 0.059)],
    )
    a.add("motor", cyl(0.053, 0.150, 48), (0, 0.175, 0))
    a.add_many(
        "motor",
        box(0.0125, 0.142, 0.0022, 0.0004),
        [((0.0575 * c, 0.175, 0.0575 * s), (0, -math.atan2(s, c), 0)) for c, s in ring(36)],
    )
    a.add(
        "motor",
        lathe([(0.066, 0.246), (0.067, 0.248), (0.067, 0.280), (0.062, 0.290), (0.050, 0.294)], 56),
    )
    a.add_many("motor", torus(0.012, 0.0011, 32, 6), [((0, 0.2945, 0), (0, 0, 0))])
    for r in (0.020, 0.028, 0.036, 0.044, 0.050):
        a.add("motor", torus(r, 0.0011, 44, 6), (0, 0.2945, 0))
    a.add_many(
        "motor",
        box(0.104, 0.0014, 0.0022, 0),
        [((0, 0.2938, 0), (0, k * math.pi / 4, 0)) for k in range(4)],
    )
    a.add("motor", box(0.062, 0.058, 0.030, 0.004), (0, 0.178, 0.074))  # terminal box and cable
    a.add("motor", box(0.066, 0.062, 0.005, 0.0015), (0, 0.178, 0.0905))
    a.add_many(
        "polished",
        cyl(0.0026, 0.002, 14),
        [((i * 0.027, 0.178 + j * 0.025, 0.0935), (FLAT, 0, 0)) for i in (-1, 1) for j in (-1, 1)],
    )
    a.add("plastic", cyl(0.0088, 0.016, 6, 0.001), (0.036, 0.170, 0.074), (0, 0, FLAT))
    a.add(
        "rubber",
        tube(
            rounded(
                [
                    (0.042, 0.170, 0.074),
                    (0.085, 0.170, 0.074),
                    (0.085, 0.02, 0.074),
                    (0.085, -0.19, 0.03),
                ],
                0.03,
            ),
            0.0042,
            10,
        ),
    )
    a.add("label", box(0.036, 0.024, 0.0008, 0), (0, 0.178, 0.0935))
    for s in (-1, 1):
        a.add("brass", cyl(0.0055, 0.018, 6, 0.0006), (s * 0.098, 0.036, 0))  # pressure tappings
    a.add(
        "steel",
        lathe([(0, 0), (0.0175, 0), (0.0175, 0.011), (0.0155, 0.012)], 36),
        (0.098, 0.060, -0.004),
        (FLAT, 0, 0),
    )
    a.add("label", cyl(0.0154, 0.001, 32), (0.098, 0.060, 0.0074), (FLAT, 0, 0))
    a.add("plastic", box(0.0012, 0.0115, 0.0006, 0), (0.0945, 0.0635, 0.0084), (0, 0, 0.72))
    a.add("casting", box(0.052, 0.14, 0.05, 0.004), (0, -0.115, 0))
    a.add("casting", box(0.13, 0.012, 0.12, 0.002), (0, -0.190, 0))
    a.add_many(
        "polished",
        cyl(0.006, 0.007, 6, 0.0006),
        [((i * 0.05, -0.181, j * 0.045), (0, 0, 0)) for i in (-1, 1) for j in (-1, 1)],
    )
    return a


def fan_ring(a: Asset, x: float, y: float, z: float, r: float) -> None:
    """Bell mouth, wire guard and the motor's struts for one fan; the wheel is ``rotor``."""
    bell = [
        (r + 0.040, 0),
        (r + 0.016, 0.006),
        (r + 0.004, 0.02),
        (r, 0.045),
        (r, 0.122),
        (r + 0.006, 0.130),
        (r + 0.010, 0.130),
        (r + 0.010, 0.122),
        (r + 0.004, 0.118),
        (r + 0.004, 0.045),
        (r + 0.008, 0.024),
        (r + 0.020, 0.010),
        (r + 0.040, 0.004),
    ]
    a.add("cabinet", lathe(bell, 80), (x, y, z))
    top, rings = y + 0.134, 11
    for k in range(rings):
        q = 0.055 + (r - 0.048) * k / (rings - 1)
        a.add("polished", torus(q, 0.0016, 72, 6), (x, top - 0.012 * (q / r) ** 4, z))
    for c, s in ring(10, 1.0, 0.1):
        path = [
            (x + c * q, top + 0.0022 - 0.012 * (q / r) ** 4, z + s * q)
            for q in [0.05 + (r - 0.045) * k / 6 for k in range(7)]
        ]
        a.add("polished", tube(path, 0.0020, 6))
    a.add("polished", cyl(0.052, 0.002, 40, 0.0004), (x, top + 0.002, z))
    for c, s in ring(3, 1.0, 0.5):
        a.add(
            "powder",
            box(r - 0.04, 0.014, 0.022, 0.002),
            (x + c * (r / 2 + 0.02), y + 0.012, z + s * (r / 2 + 0.02)),
            (0, -math.atan2(s, c), 0),
        )
    a.add("powder", cyl(0.055, 0.05, 40, 0.004), (x, y + 0.018, z))


def rotor(r: float) -> Asset:
    """The fan wheel: hub and seven swept, twisted blades with real thickness."""
    a = Asset("rotor")
    nr, nc, r0 = 14, 8, 0.070
    for blade in range(7):
        b, grid = bmesh.new(), {}
        for i in range(nr + 1):
            f = i / nr
            q = r0 + (r - r0) * f
            chord = 0.125 + 0.085 * math.sin(math.pi * (0.2 + 0.62 * f))
            pitch, sweep = 0.78 - 0.46 * f, 0.62 * f * f + blade * 2 * math.pi / 7
            for j in range(nc + 1):
                t = j / nc - 0.5
                ang = sweep + t * chord * math.cos(pitch) / q
                y = -t * chord * math.sin(pitch) + 0.020 * (0.25 - t * t)
                thick = (
                    0.0055 * math.sqrt(max(0.0, (t + 0.5) * (0.5 - t))) * 2 * (1 - 0.45 * f)
                    + 0.0003
                )
                for side in (-1, 1):
                    grid[i, j, side] = b.verts.new(
                        (q * math.cos(ang), y + side * thick / 2, q * math.sin(ang))
                    )
        for i in range(nr):
            for j in range(nc):
                for side in (-1, 1):
                    quad = [
                        grid[i, j, side],
                        grid[i + 1, j, side],
                        grid[i + 1, j + 1, side],
                        grid[i, j + 1, side],
                    ]
                    b.faces.new(quad if side < 0 else quad[::-1])
        for i in range(nr):
            for j in (0, nc):
                b.faces.new([grid[i, j, -1], grid[i, j, 1], grid[i + 1, j, 1], grid[i + 1, j, -1]])
        for j in range(nc):
            b.faces.new([grid[nr, j, -1], grid[nr, j, 1], grid[nr, j + 1, 1], grid[nr, j + 1, -1]])
        bmesh.ops.recalc_face_normals(b, faces=b.faces)
        a.add("blade", b)
    a.add(
        "blade",
        lathe(
            [
                (0, 0.034),
                (0.030, 0.033),
                (0.062, 0.026),
                (0.078, 0.012),
                (0.080, -0.030),
                (0, -0.030),
            ],
            48,
        ),
    )
    a.add_many(
        "polished", cyl(0.004, 0.004, 6), [((c, 0.0325, s), (0, 0, 0)) for c, s in ring(6, 0.036)]
    )
    return a


def cooler() -> Asset:
    """The dry cooler: two finned coils under a deck with two fans; origin under its centre."""
    a = Asset("cooler")
    w, d, y0, h = 1.62, 0.86, 0.34, 0.62
    top = y0 + h
    for x in (-w / 2, w / 2):
        for z in (-d / 2, d / 2):  # folded angle posts, feet and anchor bolts
            sx, sz = math.copysign(1, x), math.copysign(1, z)
            a.add("cabinet", box(0.06, top, 0.004, 0.001), (x - sx * 0.03, top / 2, z))
            a.add("cabinet", box(0.004, top, 0.06, 0.001), (x, top / 2, z - sz * 0.03))
            a.add("cabinet", box(0.12, 0.008, 0.12, 0.0015), (x - sx * 0.02, 0.004, z - sz * 0.02))
            a.add("polished", cyl(0.008, 0.012, 6, 0.001), (x + sx * 0.022, 0.014, z - sz * 0.055))
    for y in (y0 - 0.025, top):
        for z in (-d / 2, d / 2):
            a.add("cabinet", box(w, 0.055, 0.005, 0.0012), (0, y, z))
            a.add(
                "cabinet",
                box(w, 0.004, 0.045, 0.001),
                (0, y + (0.0275 if y > 0.6 else -0.0275), z - math.copysign(0.0225, z)),
            )
        for x in (-w / 2, w / 2):
            a.add("cabinet", box(0.005, 0.055, d, 0.0012), (x, y, 0))
    a.add("cabinet", box(0.05, h - 0.05, 0.012, 0.002), (0, y0 + h / 2, d / 2 - 0.001))
    screws = [
        ((x, y, d / 2 + 0.003), (FLAT, 0, 0))
        for y in (y0 - 0.025, top)
        for x in [-0.77 + 0.14 * k for k in range(12)]
    ]
    a.add_many("polished", cyl(0.0055, 0.003, 6, 0.0005), screws)
    coils = [d / 2 - 0.045, -d / 2 + 0.045]
    for z in coils:
        a.add("fins", box(w - 0.10, h - 0.05, 0.066, 0), (0, y0 + h / 2, z))
        for x in (-w / 2 + 0.046, w / 2 - 0.046):
            a.add("sheet", box(0.003, h - 0.04, 0.080, 0.0008), (x, y0 + h / 2, z))
        bend = tube(
            [
                (-0.018 * math.sin(math.pi * k / 10), 0.018 * math.cos(math.pi * k / 10), 0)
                for k in range(11)
            ],
            0.0062,
            10,
        )
        a.add_many(
            "copper",
            bend,
            [
                ((-w / 2 + 0.040, y0 + 0.055 + 0.0425 * k, z + s * 0.017), (0, 0, 0))
                for k in range(13)
                for s in (-1, 1)
            ],
        )
    for s in (-1, 1):  # headers with stubs into every circuit
        x, z = -w / 2 - 0.045, s * (d / 2 - 0.1)
        pipe = lathe(
            [
                (0, -h / 2 + 0.02),
                (0.012, -h / 2 + 0.022),
                (0.024, -h / 2 + 0.034),
                (0.024, h / 2 - 0.034),
                (0.012, h / 2 - 0.022),
                (0, h / 2 - 0.02),
            ],
            32,
        )
        a.add("copper", pipe, (x, y0 + h / 2, z))
        for k in range(13):
            stub = [
                (x, y0 + 0.062 + 0.0385 * k, z),
                (x + 0.045, y0 + 0.062 + 0.0385 * k, z + s * 0.02),
                (-w / 2 + 0.046, y0 + 0.055 + 0.0425 * k, z + s * 0.038),
            ]
            a.add("copper", tube(rounded(stub, 0.012, 4), 0.0055, 10))
    fans, r = (-0.4, 0.4), 0.345
    a.add(
        "cabinet",
        sheet_with_holes(w + 0.004, d + 0.004, [(x, 0, r + 0.03) for x in fans], 0.004),
        (0, top + 0.028, 0),
    )
    for x in fans:
        fan_ring(a, x, top + 0.030, 0, r)
    a.add(
        "cabinet", box(0.19, 0.27, 0.085, 0.004), (w / 2 - 0.16, y0 + 0.30, d / 2 + 0.046)
    )  # control box
    a.add("cabinet", box(0.182, 0.262, 0.004, 0.0015), (w / 2 - 0.16, y0 + 0.30, d / 2 + 0.0905))
    a.add(
        "polished",
        cyl(0.007, 0.006, 20, 0.0008),
        (w / 2 - 0.09, y0 + 0.30, d / 2 + 0.094),
        (FLAT, 0, 0),
    )
    a.add("label", box(0.075, 0.030, 0.0008, 0), (w / 2 - 0.175, y0 + 0.385, d / 2 + 0.0928))
    a.add(
        "rubber",
        tube(
            rounded(
                [
                    (w / 2 - 0.16, y0 + 0.43, d / 2 + 0.046),
                    (w / 2 - 0.16, top + 0.05, d / 2 + 0.046),
                    (w / 2 - 0.16, top + 0.05, d / 2 - 0.06),
                ],
                0.03,
            ),
            0.006,
            10,
        ),
    )
    a.add("cabinet", box(0.003, h - 0.04, d - 0.10, 0.001), (w / 2 - 0.002, y0 + h / 2, 0))
    return a


def chiller() -> Asset:
    """The air-cooled chiller: condenser coil and louvres, a service door and a roof fan."""
    a = Asset("chiller")
    w, h, d, y0 = 0.74, 0.78, 0.46, 0.08
    mid = y0 + h / 2
    for s in (-1, 1):
        a.add("powder", box(0.80, 0.05, 0.07, 0.003), (0, 0.030, s * 0.17))
        a.add("cabinet", box(0.003, h, d, 0.001), (s * w / 2, mid, 0))
        a.add_many(
            "powder",
            box(0.0016, 0.006, 0.20, 0.0005),
            [((s * (w / 2 + 0.0012), 0.55 + 0.018 * k, 0), (0, 0, 0)) for k in range(14)],
        )
    a.add("cabinet", box(w, h, 0.003, 0.001), (0, mid, -d / 2))
    a.add("cabinet", box(w, 0.004, d, 0.001), (0, y0, 0))
    a.add("cabinet", box(0.365, h - 0.012, 0.018, 0.003), (0.182, mid, d / 2 - 0.004))  # door
    a.add_many(
        "steel",
        cyl(0.007, 0.055, 20, 0.001),
        [((w / 2 - 0.004, y, d / 2 + 0.005), (0, 0, 0)) for y in (0.20, 0.47, 0.74)],
    )
    a.add("powder", box(0.022, 0.13, 0.008, 0.003), (0.036, 0.50, d / 2 + 0.007))
    a.add("steel", box(0.013, 0.095, 0.014, 0.004), (0.036, 0.505, d / 2 + 0.018))
    a.add("plastic", box(0.13, 0.075, 0.004, 0.0015), (0.20, 0.70, d / 2 + 0.006))  # control panel
    a.add("glassDark", box(0.075, 0.045, 0.002, 0.0005), (0.182, 0.704, d / 2 + 0.0085))
    a.add_many(
        "cabinet",
        cyl(0.0052, 0.003, 20, 0.0007),
        [((0.245, 0.688 + 0.016 * k, d / 2 + 0.009), (FLAT, 0, 0)) for k in range(3)],
    )
    a.add("label", box(0.085, 0.045, 0.0008, 0), (0.20, 0.22, d / 2 + 0.0056))
    x0, lw, ly, lh = -0.186, 0.35, 0.585, 0.50  # louvred opening
    a.add("cabinet", box(0.365, 0.018, 0.018, 0.002), (x0, ly + lh / 2 + 0.009, d / 2 - 0.004))
    a.add(
        "cabinet",
        box(0.365, ly - lh / 2 - y0 - 0.006, 0.018, 0.002),
        (x0, (ly - lh / 2 + y0 + 0.006) / 2, d / 2 - 0.004),
    )
    a.add_many(
        "cabinet",
        box(0.011, lh + 0.002, 0.018, 0.002),
        [((x0 + s * (lw / 2 + 0.002), ly, d / 2 - 0.004), (0, 0, 0)) for s in (-1, 1)],
    )
    a.add("fins", box(lw, lh, 0.03, 0), (x0, ly, d / 2 - 0.05))
    a.add_many(
        "cabinet",
        box(lw, 0.0022, 0.026, 0.0005),
        [((x0, ly - lh / 2 + 0.012 + 0.0228 * k, d / 2 - 0.010), (0.62, 0, 0)) for k in range(22)],
    )
    screws = [(x, y) for x in (-0.361, -0.012, 0.012, 0.354) for y in (0.105, 0.285, 0.835)]
    a.add_many(
        "polished",
        cyl(0.0055, 0.003, 20, 0.0006),
        [((x, y, d / 2 + 0.0058), (FLAT, 0, 0)) for x, y in screws],
    )
    a.add("cabinet", sheet_with_holes(w + 0.02, d + 0.02, [(0, 0, 0.205)], 0.012), (0, y0 + h, 0))
    fan_ring(a, 0, y0 + h + 0.010, 0, 0.180)
    for x in (-w / 2 - 0.018, w / 2 + 0.018):  # water connections, where the cold line passes
        flange_pair(a, (x, 0.2, 0.04), "x")
    return a


def supports() -> Asset:
    """Flanges and pipe stands of the facility line."""
    a = Asset("supports")
    for x, y, z, axis in (
        (-0.62, 0.2, 0.28, "x"),
        (0.30, 0.2, 0.28, "x"),
        (0.72, 0.62, 0.28, "y"),
        (-0.72, 0.2, 0.02, "x"),
        (-0.72, 0.2, 0.50, "z"),
    ):
        flange_pair(a, (x, y, z), axis)
    for x, z in ((0.10, 0.28), (0.55, 0.28), (-0.95, 0.02), (-0.50, 0.02)):
        a.add("powder", box(0.11, 0.006, 0.11, 0.0015), (x, 0.003, z))
        a.add("powder", box(0.030, 0.155, 0.030, 0.002), (x, 0.083, z))
        a.add("powder", box(0.030, 0.006, 0.085, 0.0015), (x, 0.163, z))
        a.add_many(
            "polished",
            cyl(0.0055, 0.008, 6, 0.0006),
            [((x + i * 0.04, 0.010, z + j * 0.04), (0, 0, 0)) for i in (-1, 1) for j in (-1, 1)],
        )
        bow = (
            [(x, 0.158, z - 0.034), (x, 0.2, z - 0.034)]
            + [
                (x, 0.2 + 0.034 * math.sin(t), z - 0.034 * math.cos(t))
                for t in [math.pi * k / 12 for k in range(1, 12)]
            ]
            + [(x, 0.2, z + 0.034), (x, 0.158, z + 0.034)]
        )
        a.add("polished", tube(bow, 0.0036, 10))
        a.add_many(
            "polished",
            cyl(0.0075, 0.005, 6, 0.0006),
            [((x, 0.169, z + s * 0.034), (0, 0, 0)) for s in (-1, 1)],
        )
    return a


def pipes_for_shadow() -> Asset:
    """Stand-ins for the pipes that the web scene draws, so that they shade the floor."""
    a, hx = Asset("pipes"), RACK_X - 0.18
    hot = [
        (hx, 0.325, 0.33),
        (hx, 0.325, 0.62),
        (-1.12, 0.325, 0.62),
        (-1.12, 0.2, 0.62),
        (-0.72, 0.2, 0.62),
        (-0.72, 0.2, 0.28),
        (0.72, 0.2, 0.28),
        (0.72, 0.85, 0.28),
        (0.865, 0.85, 0.28),
    ]
    cold = [
        (0.865, 0.42, -0.38),
        (0.66, 0.42, -0.38),
        (0.66, 0.2, -0.38),
        (-0.4, 0.2, -0.38),
        (-0.4, 0.2, 0.02),
        (-1.12, 0.2, 0.02),
        (-1.12, 0.145, 0.02),
        (-1.12, 0.145, 0.5),
        (hx, 0.145, 0.5),
        (hx, 0.145, 0.33),
    ]
    for line in (hot, cold):
        a.add("steel", tube(rounded(line, 0.026), 0.0285, 16))
    return a


# --- bake and export ------------------------------------------------------------------------------


def use_gpu(scene) -> None:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        found = [d for d in prefs.devices if d.type == kind]
        if found:
            for d in prefs.devices:
                d.use = d.type == kind
            scene.cycles.device = "GPU"
            print("baking on", kind, [d.name for d in found])
            return
    print("baking on the CPU")


def unwrap(thing) -> None:
    """Pack the ``light`` UV layer without overlaps."""
    bpy.ops.object.select_all(action="DESELECT")
    thing.select_set(True)
    bpy.context.view_layer.objects.active = thing
    thing.data.uv_layers.active = thing.data.uv_layers["light"]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(
        angle_limit=math.radians(66), island_margin=0.0015, scale_to_bounds=False
    )
    bpy.ops.object.mode_set(mode="OBJECT")


def bake(thing, size: int, folder: Path) -> None:
    image = bpy.data.images.new(f"ao_{thing.name}", size, size)
    image.colorspace_settings.name = "Non-Color"
    for material in thing.data.materials:
        material.use_nodes = True
        node = material.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        material.node_tree.nodes.active = node
    bpy.ops.object.select_all(action="DESELECT")
    thing.select_set(True)
    bpy.context.view_layer.objects.active = thing
    thing.data.uv_layers["light"].active_render = True
    thing.data.uv_layers.active = thing.data.uv_layers["light"]
    bpy.ops.object.bake(type="AO", margin=3)
    image.filepath_raw = str(folder / f"ao_{thing.name}.png")
    image.file_format = "PNG"
    image.save()


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for old in list(bpy.data.objects):
        bpy.data.objects.remove(old)
    scene, col = bpy.context.scene, bpy.context.scene.collection
    scene.render.engine = "CYCLES"
    scene.cycles.samples = AO_SAMPLES
    scene.world.light_settings.distance = AO_REACH_M
    use_gpu(scene)

    def put(asset: Asset, x: float = 0, y: float = 0, z: float = 0, k: float = 1):
        thing = asset.finish(col)
        thing.location, thing.scale = (x, -z, y), (k, k, k)
        return thing

    open_y = ROWS[OPEN_TRAY]
    baked = {
        put(rack(), RACK_X): 1024,
        put(tray_open(), RACK_X, open_y, SLIDE): 2048,
        put(exchanger_front(), RACK_X - 0.14, 0.235, 0.18): 512,
        put(pump(), -0.27, 0.2, 0.28): 1024,
        put(cooler(), 1.72, 0, -0.05): 2048,
        put(chiller(), 0.1, 0, -0.42): 1024,
        put(supports()): 512,
        put(tray_front(), RACK_X, ROWS[5]): 512,
    }
    bars, caps = (put(m, RACK_X) for m in manifold())
    repeated = [
        put(tray_shell(), RACK_X, ROWS[5]),
        next(t for t in baked if t.name == "tray_front"),
        put(coupling(), RACK_X, ROWS[5]),
    ]
    wheel = put(rotor(0.335), 1.32, 1.045, -0.05)
    exported = [*baked, bars, caps, repeated[0], repeated[2], wheel]
    # neighbours that only cast shade
    extra = [put(pipes_for_shadow())]
    for thing in repeated:
        for i, y in enumerate(ROWS):
            if i not in (5, OPEN_TRAY) or (i == OPEN_TRAY and thing.name == "coupling"):
                twin = bpy.data.objects.new("shade", thing.data)
                twin.location = (RACK_X, 0, y)
                col.objects.link(twin)
                extra.append(twin)
    for data, places in (
        (bpy.data.objects["pump"].data, [(RACK_X + 0.1, -0.36, 0.2, 0.5)]),
        (wheel.data, [(2.12, 0.05, 1.045, 1), (0.1, 0.42, 0.925, 0.52)]),
    ):
        for x, y, z, k in places:
            twin = bpy.data.objects.new("shade", data)
            twin.location, twin.scale = (x, y, z), (k, k, k)
            col.objects.link(twin)
            extra.append(twin)
    floor_mesh = bpy.data.meshes.new("floor")
    floor_mesh.from_pydata(
        [(-4.5, -4.5, 0), (4.5, -4.5, 0), (4.5, 4.5, 0), (-4.5, 4.5, 0)], [], [(0, 1, 2, 3)]
    )
    layer = floor_mesh.uv_layers.new(name="light")
    for loop, uv in zip(layer.data, ((0, 0), (1, 0), (1, 1), (0, 1)), strict=True):
        loop.uv = uv
    floor_mesh.materials.append(bpy.data.materials.new("floor"))
    floor = bpy.data.objects.new("floor", floor_mesh)
    col.objects.link(floor)

    bpy.context.view_layer.update()
    for thing in exported:
        unwrap(thing)
    for thing, size in {**baked, floor: 2048}.items():
        bake(thing, size, folder)
        print("baked", thing.name)
    for thing in extra + [floor]:
        bpy.data.objects.remove(thing)
    for thing in exported:
        thing.data.uv_layers["detail"].active_render = True
        thing.data.uv_layers.active = thing.data.uv_layers["detail"]
        print(f"{thing.name}: {sum(len(p.vertices) - 2 for p in thing.data.polygons)} triangles")
    for material in bpy.data.materials:  # the web scene has its own materials, matched by name
        material.node_tree.nodes.clear()
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(
        filepath=str(folder / "equipment.glb"),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_animations=False,
        export_image_format="NONE",
    )
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "equipment.blend"))


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]))
