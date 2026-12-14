"""Committed notebooks keep their outputs, so check what a reader sees (decisions.md D26).

Reads the JSON only: no Jupyter and no dataset, so it also runs in CI.
"""

import json

import pytest

from dcct.physics.config import REPO_ROOT

EDA = REPO_ROOT / "notebooks" / "02_eda.ipynb"
MAX_BYTES = 2_000_000
STATIC_MIME = {"text/plain", "text/html", "text/markdown", "image/png"}  # GitHub renders these


@pytest.fixture(scope="module")
def code_cells() -> list[dict]:
    cells = json.loads(EDA.read_text(encoding="utf-8"))["cells"]
    return [c for c in cells if c["cell_type"] == "code"]


def _text(cell: dict) -> str:
    return "".join("".join(o.get("text", "")) + "".join(o.get("data", {}).get("text/plain", ""))
                   for o in cell["outputs"])


def test_notebook_is_small_enough_to_commit():
    assert EDA.stat().st_size < MAX_BYTES


def test_executed_once_in_order_without_errors(code_cells):
    assert [c["execution_count"] for c in code_cells] == list(range(1, len(code_cells) + 1))
    outputs = [o for c in code_cells for o in c["outputs"]]
    assert not [o for o in outputs if o["output_type"] == "error"]
    assert not [o for o in outputs if o.get("name") == "stderr"]


def test_outputs_are_static(code_cells):
    mimes = {m for c in code_cells for o in c["outputs"] for m in o.get("data", {})}
    assert mimes <= STATIC_MIME


def test_first_cell_shows_official_provenance(code_cells):
    first = _text(code_cells[0])
    assert "data/generated/operating_v" in first
    assert "git_commit" in first and "sha256" in first
    assert "git_dirty: False" in first


def test_text_is_not_mis_decoded():
    # "jupyter execute" reads with the locale encoding: on Windows, run it with PYTHONUTF8=1.
    raw = EDA.read_text(encoding="utf-8")
    assert not [s for s in ("Â", "â") if s in raw]  # UTF-8 bytes read as cp1252


def test_outputs_hold_no_user_paths():
    raw = EDA.read_text(encoding="utf-8")
    assert not [s for s in ("Users\\\\", "/home/", "OneDrive") if s in raw]
