# dc-coldplate-twin

Physics-based digital twin + ML surrogate + risk-aware optimizer for direct-to-chip liquid cooling of an AI rack.

**Status: Day 1 scaffold.** No physics is implemented yet. The full README (hero figure, key numbers, validation table, limitations) is written in Week 4.

## Quick start
```bash
conda activate dcct
pip install -e ".[dev]"
python scripts/make_property_tables.py
pytest
ruff check .
```

See `SPEC.md` (local only) for the project specification and `docs/` for decisions, assumptions and physics derivations.
