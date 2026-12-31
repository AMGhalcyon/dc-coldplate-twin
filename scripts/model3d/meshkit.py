"""Mesh helpers for build_equipment.py; runs inside Blender (decisions.md D44).

Everything is written in the web scene's axes (x right, y up, z to the front, metres) and turned to
Blender's at the end, so a coordinate here is the same number in ``app/static/rack_model.js``.
"""

import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

TO_BLENDER = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
SHARP_RAD = math.radians(32)
FLAT = math.pi / 2


def ring(n: int, radius: float = 1.0, start: float = 0.0) -> list[tuple[float, float]]:
    """``n`` points on a circle."""
    return [
        (
            radius * math.cos(start + 2 * math.pi * k / n),
            radius * math.sin(start + 2 * math.pi * k / n),
        )
        for k in range(n)
    ]


def box(w: float, h: float, d: float, r: float = 0.0015, seg: int = 1) -> bmesh.types.BMesh:
    """A block with rounded edges."""
    b = bmesh.new()
    bmesh.ops.create_cube(b, size=1)
    bmesh.ops.scale(b, vec=(w, h, d), verts=b.verts)
    r = min(r, 0.45 * min(w, h, d))
    if r > 0 and seg:
        bmesh.ops.bevel(b, geom=b.edges[:], offset=r, segments=seg, profile=0.5, affect="EDGES")
    return b


def cyl(r: float, h: float, n: int = 32, bevel: float = 0.0, r2: float | None = None):
    """A cylinder or cone along y, its rims broken by ``bevel``."""
    b = bmesh.new()
    bmesh.ops.create_cone(
        b, cap_ends=True, segments=n, radius1=r, radius2=r if r2 is None else r2, depth=h
    )
    if bevel:
        rims = [e for e in b.edges if abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-9]
        bmesh.ops.bevel(b, geom=rims, offset=bevel, segments=1, affect="EDGES")
    bmesh.ops.rotate(b, matrix=Matrix.Rotation(-FLAT, 3, "X"), verts=b.verts)
    return b


def lathe(profile: list[tuple[float, float]], n: int = 48, closed: bool = False):
    """A surface of revolution about y from (radius, height) points."""
    b = bmesh.new()
    rows = [[b.verts.new((r * c, y, r * s)) for c, s in ring(n)] for r, y in profile]
    pairs = list(zip(rows, rows[1:], strict=False)) + ([(rows[-1], rows[0])] if closed else [])
    for low, high in pairs:
        for k in range(n):
            b.faces.new((low[k], high[k], high[(k + 1) % n], low[(k + 1) % n]))
    bmesh.ops.remove_doubles(b, verts=b.verts, dist=1e-7)
    return b


def torus(big: float, small: float, n: int = 64, m: int = 8):
    """A ring around y."""
    return lathe([(big + a, c) for a, c in ring(m, small)], n, closed=True)


def tube(points: list, radius, n: int = 14):
    """A tube along ``points``; ``radius`` is one number or one per point."""
    path = [Vector(p) for p in points]
    radii = radius if isinstance(radius, list) else [radius] * len(path)
    b, rows = bmesh.new(), []
    side = None
    for i, p in enumerate(path):
        along = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        if side is None:
            side = along.orthogonal().normalized()
        side = (side - along * side.dot(along)).normalized()
        other = along.cross(side)
        rows.append([b.verts.new(p + side * c + other * s) for c, s in ring(n, radii[i])])
    for low, high in zip(rows, rows[1:], strict=False):
        for k in range(n):
            b.faces.new((low[k], low[(k + 1) % n], high[(k + 1) % n], high[k]))
    b.faces.new(rows[0][::-1])
    b.faces.new(rows[-1])
    return b


def rounded(points: list, bend: float, steps: int = 7) -> list:
    """A polyline with its corners rounded, for ``tube``."""
    p = [Vector(q) for q in points]
    out = [p[0]]
    for i in range(1, len(p) - 1):
        a = p[i] + (p[i - 1] - p[i]).normalized() * bend
        c = p[i] + (p[i + 1] - p[i]).normalized() * bend
        out += [
            (1 - t) ** 2 * a + 2 * t * (1 - t) * p[i] + t * t * c
            for t in (k / steps for k in range(steps + 1))
        ]
    return [*out, p[-1]]


def prism(outline: list[tuple[float, float]], depth: float, r: float = 0.0):
    """A polygon in x-y pushed along z, centred on z = 0."""
    b = bmesh.new()
    face = b.faces.new([b.verts.new((x, y, -depth / 2)) for x, y in outline])
    top = bmesh.ops.extrude_face_region(b, geom=[face])["geom"]
    bmesh.ops.translate(
        b, vec=(0, 0, depth), verts=[g for g in top if isinstance(g, bmesh.types.BMVert)]
    )
    bmesh.ops.recalc_face_normals(b, faces=b.faces)
    if r:
        bmesh.ops.bevel(b, geom=b.edges[:], offset=r, segments=2, affect="EDGES")
    return b


def holed_sheet(cols: int, rows: int, pitch: tuple, hole: tuple, depth: float):
    """A sheet in x-y with a grid of rectangular holes, with the holes' walls, centred on 0."""
    b, (px, py), (hx, hy) = bmesh.new(), pitch, hole
    for i in range(cols):
        for j in range(rows):
            cx, cy = (i - (cols - 1) / 2) * px, (j - (rows - 1) / 2) * py
            corners = ((-1, -1), (1, -1), (1, 1), (-1, 1))
            out = [b.verts.new((cx + sx * px / 2, cy + sy * py / 2, 0)) for sx, sy in corners]
            rim = [b.verts.new((cx + sx * hx / 2, cy + sy * hy / 2, 0)) for sx, sy in corners]
            back = [b.verts.new((v.co.x, v.co.y, -depth)) for v in rim]
            for k in range(4):
                m = (k + 1) % 4
                b.faces.new((out[k], out[m], rim[m], rim[k]))
                b.faces.new((rim[k], rim[m], back[m], back[k]))
    bmesh.ops.remove_doubles(b, verts=b.verts, dist=1e-6)
    return b


class Asset:
    """One exported node: meshes gathered by material."""

    def __init__(self, name: str):
        self.name, self.bm, self.materials = name, bmesh.new(), []

    def add(self, material: str, part, at=(0, 0, 0), turn=(0, 0, 0)) -> "Asset":
        """Place a mesh (it is used up) and give it a material."""
        return self.add_many(material, part, [(at, turn)])

    def add_many(self, material: str, part, places: list) -> "Asset":
        """The same mesh at each (position, Euler turn)."""
        if material not in self.materials:
            self.materials.append(material)
        index = self.materials.index(material)
        source = bpy.data.meshes.new("part")
        for f in part.faces:
            f.material_index = index
        part.to_mesh(source)
        part.free()
        for at, turn in places:
            copy = source.copy()
            copy.transform(Matrix.Translation(at) @ Euler(turn).to_matrix().to_4x4())
            self.bm.from_mesh(copy)
            bpy.data.meshes.remove(copy)
        bpy.data.meshes.remove(source)
        return self

    def finish(self, collection) -> bpy.types.Object:
        """The Blender object: box-projected detail UVs [1 = 1 m], lightmap UVs, clean normals."""
        detail = self.bm.loops.layers.uv.new("detail")
        self.bm.loops.layers.uv.new("light")
        for face in self.bm.faces:
            n = [abs(c) for c in face.normal]
            a, b = {0: (2, 1), 1: (0, 2), 2: (0, 1)}[n.index(max(n))]
            for loop in face.loops:
                loop[detail].uv = (loop.vert.co[a], loop.vert.co[b])
        mesh = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(mesh)
        self.bm.free()
        for name in self.materials:
            mesh.materials.append(bpy.data.materials.get(name) or bpy.data.materials.new(name))
        mesh.transform(TO_BLENDER)
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=SHARP_RAD)
        thing = bpy.data.objects.new(self.name, mesh)
        collection.objects.link(thing)
        weigh = thing.modifiers.new("normals", "WEIGHTED_NORMAL")
        weigh.keep_sharp = True
        return thing
