"""Determinism modes: identical score, PV and node count in-process and cross-process."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from chess_observatory.core.fen import parse_fen
from chess_observatory.core.make import Board
from chess_observatory.core.moves import move_to_uci
from chess_observatory.search.engine import SearchMode, iterative_search, resolve_context
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
ROOT = Path(__file__).resolve().parents[2]

SCRIPT = f"""
import json
from chess_observatory.core.fen import parse_fen
from chess_observatory.core.make import Board
from chess_observatory.core.moves import move_to_uci
from chess_observatory.search.engine import iterative_search, resolve_context
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry

board = Board(parse_fen({START!r}))
context = resolve_context(
    limits=SearchLimits(depth=3),
    params=ParamRegistry(),
    evaluate=material_evaluate,
)
result = iterative_search(board, context)
print(json.dumps({{
    "score": result.score,
    "pv": [move_to_uci(move) for move in result.pv],
    "nodes": result.nodes,
}}))
"""


def _run_in_process() -> dict[str, object]:
    board = Board(parse_fen(START))
    context = resolve_context(
        limits=SearchLimits(depth=3),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    result = iterative_search(board, context)
    return {
        "score": result.score,
        "pv": [move_to_uci(move) for move in result.pv],
        "nodes": result.nodes,
    }


def test_node_deterministic_search_is_stable_in_process() -> None:
    first = _run_in_process()
    second = _run_in_process()
    assert first == second


def test_node_deterministic_search_is_stable_across_processes() -> None:
    local = _run_in_process()
    completed = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )
    remote = json.loads(completed.stdout)
    assert remote == local


def test_time_best_and_proof_are_distinct_modes() -> None:
    board = Board(parse_fen(START))
    time_context = resolve_context(
        limits=SearchLimits(movetime_ms=50),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    proof_context = resolve_context(
        limits=SearchLimits(depth=2),
        params=ParamRegistry(),
        evaluate=material_evaluate,
        mode=SearchMode.PROOF,
    )
    assert time_context.mode is SearchMode.TIME_BEST
    assert proof_context.mode is SearchMode.PROOF
    assert iterative_search(board, proof_context).aborted is False
