"""Images of the app's 3D scene: baked shadow to WebP, and the circuit board (decisions.md D44).

    python scripts/model3d/pack_images.py BAKE_DIR      # from the repository root

``BAKE_DIR`` is the output folder of build_equipment.py. Writes ``app/static/ao_*.webp`` and
``app/static/board.webp``. The board is drawn, not a real layout: bundles of traces run from the
chips to the connectors at the back.
"""

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

STATIC = Path(__file__).resolve().parents[2] / "app" / "static"
WIDTH_M, DEPTH_M, CENTRE_Z_M = 0.44, 0.66, 0.01  # the board of build_equipment.py
PX_PER_M = 4600
CHIPS = [
    (0.115, 0.23),
    (-0.115, 0.23),
    (-0.115, 0.09),
    (0.115, 0.09),
    (-0.115, -0.07),
    (0.115, -0.07),
]
MASK, POUR, TRACE, EDGE = (10, 25, 21), (13, 31, 26), (24, 56, 46), (17, 41, 34)
GOLD, SILK = (156, 124, 66), (150, 162, 154)


def spot(x_m: float, z_m: float) -> tuple[float, float]:
    """Board metres to pixels; the back edge is at the top."""
    return (x_m + WIDTH_M / 2) * PX_PER_M, (z_m - CENTRE_Z_M + DEPTH_M / 2) * PX_PER_M


def bundle(draw: ImageDraw.ImageDraw, start: tuple, end: tuple, lines: int, gap_m: float) -> None:
    """Parallel traces from start to end [m]: straight, a 45° jog, straight; via at each end."""
    (x0, z0), (x1, z1) = start, end
    turn_z = z0 + (z1 - z0) * 0.45
    jog = abs(x1 - x0) * (1 if z1 > z0 else -1)
    for k in range(lines):
        o = (k - (lines - 1) / 2) * gap_m
        slip = o * 0.42 * (1 if (x1 > x0) == (z1 > z0) else -1)
        path = [(x0 + o, z0), (x0 + o, turn_z - slip), (x1 + o, turn_z + jog - slip), (x1 + o, z1)]
        draw.line([spot(*p) for p in path], fill=TRACE, width=2, joint="curve")
        for x, z in (path[0], path[-1]):
            px, py = spot(x, z)
            draw.ellipse((px - 4, py - 4, px + 4, py + 4), fill=GOLD)
            draw.ellipse((px - 1.6, py - 1.6, px + 1.6, py + 1.6), fill=(6, 12, 10))


def frame(
    draw: ImageDraw.ImageDraw, x: float, z: float, w: float, d: float, name: str, font
) -> None:
    """Silkscreen outline with corner marks, a pin-1 dot and a reference."""
    left, top = spot(x - w / 2, z - d / 2)
    right, low = spot(x + w / 2, z + d / 2)
    for cx, sx in ((left, 1), (right, -1)):
        for cy, sy in ((top, 1), (low, -1)):
            draw.line((cx, cy, cx + sx * 34, cy), fill=SILK, width=3)
            draw.line((cx, cy, cx, cy + sy * 34), fill=SILK, width=3)
    draw.ellipse((left - 18, top - 3, left - 8, top + 7), fill=SILK)
    draw.text((left + 44, top - 26), name, fill=SILK, font=font)


def board() -> Image.Image:
    rng = random.Random(7)
    image = Image.new("RGB", (round(WIDTH_M * PX_PER_M), round(DEPTH_M * PX_PER_M)), MASK)
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(size=22)
    for x, z, w, d in (
        (0, 0.16, 0.085, 0.24),
        (-0.115, 0.01, 0.13, 0.035),
        (0.115, 0.01, 0.13, 0.035),
        (0, -0.16, 0.42, 0.09),
    ):
        draw.rounded_rectangle(
            (*spot(x - w / 2, z - d / 2), *spot(x + w / 2, z + d / 2)),
            26,
            fill=POUR,
            outline=EDGE,
            width=2,
        )
    for i, (x, z) in enumerate(CHIPS):
        for s in (-1, 0, 1):
            target = max(-0.19, min(0.19, x * 0.55 + s * 0.052))
            bundle(
                draw, (x + s * 0.036, z - 0.045), (target + 0.011 * (i % 2), -0.268), 11, 0.00105
            )
        if z > 0.1:
            bundle(draw, (x * 0.72, 0.17), (x * 0.72, 0.148), 26, 0.0011)
    for z in (0.215, 0.105, -0.055):  # chip to chip, across the middle
        for k in range(18):
            y = z + (k - 9) * 0.00105
            jog = 0.012 * (1 if z > 0.1 else -1)
            draw.line(
                [
                    spot(-0.062, y),
                    spot(-0.02 - 0.0005 * k, y),
                    spot(-0.008 - 0.0005 * k, y + jog),
                    spot(0.008 + 0.0005 * k, y + jog),
                    spot(0.02 + 0.0005 * k, y),
                    spot(0.062, y),
                ],
                fill=TRACE,
                width=2,
                joint="curve",
            )
    for _ in range(1500):  # stitching vias on a grid
        px, py = spot(
            round(rng.uniform(-0.215, 0.215) / 0.004) * 0.004,
            round(rng.uniform(-0.315, 0.335) / 0.004) * 0.004,
        )
        draw.ellipse((px - 3, py - 3, px + 3, py + 3), fill=(92, 78, 48))
    for i, (x, z) in enumerate(CHIPS):
        frame(
            draw, x, z, 0.142, 0.132, f"{'GPU' if i < 4 else 'CPU'} {i if i < 4 else i - 4}", font
        )
    for k in range(6):
        frame(draw, -0.165 + 0.066 * k, -0.286, 0.060, 0.030, f"J{k + 1}", font)
    frame(draw, 0, -0.150, 0.046, 0.046, "U40", font)
    for x in (-0.208, 0.208):
        for z in (-0.30, -0.13, 0.02, 0.16, 0.325):
            px, py = spot(x, z)
            draw.ellipse((px - 24, py - 24, px + 24, py + 24), fill=GOLD)
            draw.ellipse((px - 12, py - 12, px + 12, py + 12), fill=(20, 22, 22))
    return image


def main(bake: Path) -> None:
    for path in sorted(bake.glob("ao_*.png")):
        Image.open(path).convert("L").save(STATIC / f"{path.stem}.webp", quality=72, method=6)
    board().resize((1536, 2304), Image.LANCZOS).save(STATIC / "board.webp", quality=80, method=6)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
