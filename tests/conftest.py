"""Shared fixtures: supply, loop and per-plate fluids at the golden-case temperature
(40 °C, PG25)."""

import pytest

from dcct.physics.props import props


@pytest.fixture(scope="session")
def fluids_40C():
    p = props("pg25", 40.0)
    return {"sup": p, "tcs": p, "gpu": [p, p], "cpu": [p, p]}
