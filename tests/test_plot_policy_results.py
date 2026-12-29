"""The two result figures: their numbers, and that no text overlaps or leaves the page."""

import importlib
import itertools

import pandas as pd
import pytest

from dcct.physics.config import REPO_ROOT


@pytest.fixture(scope="module")
def plot():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(REPO_ROOT / "scripts"))
        return importlib.import_module("plot_policy_results")


def test_the_changes_are_against_b_w32(plot):
    split = pd.DataFrame([{"site": s, "workload": w, "w_class": "W32", "E_B_MWh": 1000.0,
                           "from_fixed_pct": 1.0, "saving_pct": 2.0}
                          for s in plot.SITES for w in plot.WORKLOADS])
    annual = pd.DataFrame([{"site": s, "workload": w, "w_class": "W32", "policy": "A",
                            "E_total_MWh": 1050.0, "hours_any_uncontrolled": 7}
                           for s in plot.SITES for w in plot.WORKLOADS])
    rows = plot.comparison_rows(split, annual)
    assert len(rows) == 6 and rows["site"].tolist()[:3] == ["phoenix", "phoenix", "ashburn"]
    assert rows.iloc[0][["A", "F", "C", "A_hours"]].tolist() == [5.0, -1.0, -2.0, 7]


def test_no_text_overlaps_and_none_leaves_the_page(plot):
    for name, fig in plot.figures().items():
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        undrawn = {tick.label1 for ax in fig.axes for tick in ax.xaxis.get_major_ticks()
                   if not ax.get_xlim()[0] <= tick.get_loc() <= ax.get_xlim()[1]}
        texts = [t for t in fig.findobj(plot.plt.Text)
                 if t.get_visible() and t.get_text() and t not in undrawn]
        boxes = [(t.get_text(), t.get_window_extent(renderer)) for t in texts]
        page = fig.bbox
        for text, box in boxes:
            assert box.x0 >= 0 and box.x1 <= page.x1 and box.y0 >= 0 and box.y1 <= page.y1, (
                name, text)
        over = [(a, b) for (a, p), (b, q) in itertools.combinations(boxes, 2) if p.overlaps(q)]
        assert not over, (name, over)
        plot.plt.close(fig)
