"""Search presets: all six efforts, their limits and their determinism contract."""

from __future__ import annotations

import pytest

from chess_observatory.search.engine import SearchMode
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.presets import PRESETS, context_for, resolve_preset


def test_all_six_presets_exist() -> None:
    assert set(PRESETS) == {"fast", "balanced", "deep", "proof", "analysis", "experiment"}
    for name in PRESETS:
        assert resolve_preset(name).name == name


def test_unknown_preset_is_a_clean_error() -> None:
    with pytest.raises(KeyError, match="unknown search preset"):
        resolve_preset("turbo")


def test_fast_is_time_bounded() -> None:
    preset = resolve_preset("fast")
    assert preset.movetime_ms == 300.0
    assert preset.max_depth == 4
    assert preset.mode is SearchMode.TIME_BEST
    context = context_for("fast", evaluate=material_evaluate)
    assert context.max_depth == 4
    assert context.limits.movetime_ms == 300.0
    assert context.mode is SearchMode.TIME_BEST


def test_proof_disables_heuristics_and_uses_proof_mode() -> None:
    context = context_for("proof", evaluate=material_evaluate)
    assert context.mode is SearchMode.PROOF
    assert context.max_depth == 20
    assert context.pvs is False
    assert context.aspiration is False
    assert context.null_move is False
    assert context.delta_prune is False


def test_analysis_keeps_a_time_budget_and_a_real_depth_cap() -> None:
    context = context_for("analysis", evaluate=material_evaluate)
    assert context.mode is SearchMode.TIME_BEST
    assert context.limits.movetime_ms == 5000.0
    assert context.max_depth == 64
