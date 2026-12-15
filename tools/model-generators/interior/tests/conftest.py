from __future__ import annotations

import time
from dataclasses import dataclass

import pytest
from build123d import Compound

from interior_models import build, combinations, key


@dataclass
class Built:
    params: dict[str, str]
    root: Compound
    labels: dict[str, str]
    seconds: float


@pytest.fixture(scope="session")
def built() -> dict[str, Built]:
    """All 6 ENUM combinations (default size), built once per test session."""
    out: dict[str, Built] = {}
    for params in combinations():
        t0 = time.perf_counter()
        root, labels = build(params)
        out[key(params)] = Built(params, root, labels, time.perf_counter() - t0)
    return out
