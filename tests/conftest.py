"""Shared fixtures: supply, loop and per-plate fluids at the golden-case temperature
(40 °C, PG25)."""

import itertools

import pytest
from matplotlib.text import Text

from dcct.physics.props import props


@pytest.fixture(scope="session")
def fluids_40C():
    p = props("pg25", 40.0)
    return {"sup": p, "tcs": p, "gpu": [p, p], "cpu": [p, p]}


def _assert_text_fits(fig, name: str) -> None:
    """No text of a matplotlib figure overlaps another or leaves the page."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    undrawn = {tick.label1 for ax in fig.axes for axis, lim in ((ax.xaxis, ax.get_xlim()),
                                                                 (ax.yaxis, ax.get_ylim()))
               for tick in axis.get_major_ticks()
               if not min(lim) <= tick.get_loc() <= max(lim)}
    texts = [t for t in fig.findobj(Text) if t.get_visible() and t.get_text() and t not in undrawn]
    boxes = [(t.get_text(), t.get_window_extent(renderer)) for t in texts]
    page = fig.bbox
    for text, box in boxes:
        assert box.x0 >= 0 and box.x1 <= page.x1 and box.y0 >= 0 and box.y1 <= page.y1, (name, text)
    over = [(a, b) for (a, p), (b, q) in itertools.combinations(boxes, 2) if p.overlaps(q)]
    assert not over, (name, over)


@pytest.fixture(scope="session")
def assert_text_fits():
    return _assert_text_fits
