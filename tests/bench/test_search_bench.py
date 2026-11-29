"""Phase 2 search benchmarks: nps, depth/second, TT hit rate and eval cost.

These are honest harness checks, not shared-runner thresholds. Run them with::

    uv run pytest tests/bench/test_search_bench.py -q --benchmark-only
"""

from __future__ import annotations

import pytest

from chess_observatory.core.fen import parse_fen
from chess_observatory.core.make import Board
from chess_observatory.search.engine import SearchResult, iterative_search, resolve_context
from chess_observatory.search.eval import material_evaluate
from chess_observatory.search.limits import SearchLimits
from chess_observatory.search.params import ParamRegistry
from chess_observatory.search.tt import (
    ArrayTranspositionTable,
    Bound,
    TranspositionTable,
    TTEntry,
)

pytestmark = pytest.mark.bench

MIDDLEGAME = "r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P1B2/2PBPN2/PP1N1PPP/R2Q1RK1 w - - 0 9"


def _search(depth: int) -> SearchResult:
    board = Board(parse_fen(MIDDLEGAME))
    context = resolve_context(
        limits=SearchLimits(depth=depth),
        params=ParamRegistry(),
        evaluate=material_evaluate,
    )
    return iterative_search(board, context)


def test_search_nodes_per_second(benchmark) -> None:
    result = benchmark(lambda: _search(5))
    assert result.nodes > 0
    assert result.nps > 0.0
    assert result.pv
    assert result.depth == 5


def test_search_depth_per_second(benchmark) -> None:
    result = benchmark(lambda: _search(6))
    seconds = result.elapsed_ms / 1000.0
    assert result.depth == 6
    assert seconds > 0.0
    assert result.depth / seconds > 0.0


def test_transposition_table_gets_hits() -> None:
    result = _search(5)
    stores, hits, misses = result.tt_stats
    assert stores > 0
    assert hits > 0
    assert hits + misses > 0
    assert hits / (hits + misses) > 0.0


def test_material_evaluation_cost(benchmark) -> None:
    position = parse_fen(MIDDLEGAME)
    score = benchmark(lambda: material_evaluate(position))
    assert isinstance(score, float)


@pytest.mark.parametrize(
    "table_type",
    [TranspositionTable, ArrayTranspositionTable],
    ids=["dict", "array"],
)
def test_transposition_table_throughput(benchmark, table_type) -> None:
    """Measure the two TT implementations behind the same store/lookup contract."""

    def run() -> int:
        table = table_type(capacity=4096)
        for key in range(2000):
            table.store(TTEntry(key=key, depth=key % 8, flag=Bound.EXACT, value=float(key)))
        return sum(1 for key in range(2000) if table.lookup(key, 0) is not None)

    assert benchmark(run) == 2000
