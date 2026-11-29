"""Transposition table behaviour: bounds, capacity and statistics.

The same contract is exercised against both implementations: the bucketed
dictionary table and the preallocated array-backed variant (plan item 3).
"""

from __future__ import annotations

import pytest

from chess_observatory.search.tt import (
    ArrayTranspositionTable,
    Bound,
    TranspositionTable,
    TTEntry,
)

TT_TYPES = [TranspositionTable, ArrayTranspositionTable]


@pytest.fixture(params=TT_TYPES, ids=["dict", "array"])
def table_class(
    request: pytest.FixtureRequest,
) -> type[TranspositionTable | ArrayTranspositionTable]:
    return request.param


def _entry(key: int, depth: int, value: float, move: int | None = None) -> TTEntry:
    return TTEntry(key=key, depth=depth, flag=Bound.EXACT, value=value, move=move)


def test_store_and_lookup_round_trip(table_class) -> None:
    table = table_class()
    entry = _entry(key=7, depth=4, value=12.5, move=1234)
    table.store(entry)
    assert table.lookup(7, 4) == entry
    assert table.size == 1
    assert table.stats == (1, 1, 0)


def test_lookup_returns_none_for_an_unstored_key(table_class) -> None:
    table = table_class()
    assert table.lookup(3, 2) is None
    assert table.stats == (0, 0, 1)


def test_lookup_requires_the_stored_depth(table_class) -> None:
    table = table_class()
    table.store(_entry(key=7, depth=2, value=1.0))
    assert table.lookup(7, 3) is None
    assert table.lookup(7, 1).depth == 2


def test_store_uses_bound_flags_and_moves(table_class) -> None:
    table = table_class()
    table.store(TTEntry(key=9, depth=3, flag=Bound.LOWER, value=90.0, move=88))
    found = table.lookup(9, 3)
    assert found is not None
    assert found.flag is Bound.LOWER
    assert found.move == 88


def test_capacity_evicts_when_exceeded(table_class) -> None:
    table = table_class(capacity=2)
    table.store(_entry(key=1, depth=1, value=1.0))
    table.store(_entry(key=2, depth=1, value=2.0))
    assert table.size == 2
    table.store(_entry(key=3, depth=1, value=3.0))
    assert table.size == 2


def test_capacity_must_be_positive(table_class) -> None:
    with pytest.raises(ValueError):
        table_class(capacity=0)


def test_clear_resets_entries_and_statistics(table_class) -> None:
    table = table_class()
    table.store(_entry(key=1, depth=1, value=1.0))
    assert table.size == 1
    table.clear()
    assert table.size == 0
    assert table.stats == (0, 0, 0)


def test_probe_ignores_the_requested_depth(table_class) -> None:
    table = table_class()
    table.store(_entry(key=7, depth=1, value=1.0, move=42))
    found = table.probe(7)
    assert found is not None
    assert found.move == 42
    assert table.lookup(7, 2) is None


def test_new_search_advances_the_generation(table_class) -> None:
    table = table_class()
    assert table.generation == 0
    table.new_search()
    assert table.generation == 1
    table.store(_entry(key=1, depth=1, value=1.0))
    assert table.probe(1).generation == 1


def test_bucketed_capacity_never_exceeds_the_cap(table_class) -> None:
    table = table_class(capacity=3, bucket_size=2)
    for key in range(20):
        table.store(_entry(key=key, depth=key % 5, value=float(key)))
    assert table.size <= 3


def test_from_megabytes_sizes_a_table(table_class) -> None:
    table = table_class.from_megabytes(16)
    assert table.capacity > 1
    assert table.size == 0
