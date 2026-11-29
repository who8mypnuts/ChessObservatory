"""Stress: random positions at depth 6, no exceptions and legal PVs.

The default run is deliberately small so the ordinary suite stays quick. The
Phase 2 gate runs the full set explicitly::

    CHESS_OBS_STRESS_POSITIONS=10000 CHESS_OBS_STRESS_WORKERS=10 \\
        pytest tests/unit/test_search_stress.py -q

Positions are sparse random placements (4-8 pieces) so a depth-6 search stays
fast enough to make 10k positions practical. ``tools/stress_search.py`` runs the
same gate outside pytest and prints a report.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.slow

POSITIONS = int(os.environ.get("CHESS_OBS_STRESS_POSITIONS", "100"))
DEPTH = int(os.environ.get("CHESS_OBS_STRESS_DEPTH", "6"))
SEED = int(os.environ.get("CHESS_OBS_STRESS_SEED", "20261127"))
WORKERS = int(os.environ.get("CHESS_OBS_STRESS_WORKERS", "1"))
TOOL = Path(__file__).resolve().parents[2] / "tools" / "stress_search.py"


def _load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("stress_search_tool", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


stress_search = _load_tool()


def test_random_positions_at_depth_six_are_clean() -> None:
    report = stress_search.stress(POSITIONS, DEPTH, SEED, workers=WORKERS)
    assert report.positions == POSITIONS
    assert report.nodes > 0
    assert report.clean, report.failures[:5]
