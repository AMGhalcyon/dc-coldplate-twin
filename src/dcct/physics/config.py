"""Config loading (SPEC §6: no magic numbers in code; everything from config/*.json)."""

import json
from pathlib import Path

# an installed wheel carries config/, data/properties/ and models/ in dcct/_files (D48)
_PACKAGED = Path(__file__).resolve().parents[1] / "_files"
REPO_ROOT = _PACKAGED if _PACKAGED.is_dir() else Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = REPO_ROOT / "config" / "reference_rack.json"


def load_config(path: str | Path = DEFAULT_CONFIG) -> dict:
    """Read a config JSON file.

    Args:
        path: JSON file [-]; default ``config/reference_rack.json`` in the repo root.

    Returns:
        Parsed config as nested dicts. Units are encoded in the key suffixes.
    """
    return json.loads(Path(path).read_text())
