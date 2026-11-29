"""Transposition table with buckets, bounds, aging and capacity control (Phase 2, step 3)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

DEFAULT_BUCKET_SIZE = 4
DEFAULT_BYTES_PER_ENTRY = 128


class Bound(StrEnum):
    """Search bound carried by a stored entry."""

    EXACT = "exact"
    LOWER = "lower"
    UPPER = "upper"


@dataclass(frozen=True, slots=True)
class TTEntry:
    """One stored result: the position key it belongs to, depth, bound and value."""

    key: int
    depth: int
    flag: Bound
    value: float
    move: int | None = None
    generation: int = 0


class TranspositionTable:
    """Bucketed transposition table keyed by position key.

    Each bucket holds a small number of entries. A store replaces the oldest,
    shallowest entry when the bucket is full, and the whole table is capped at
    ``capacity`` live entries. ``new_search`` advances the generation so aging
    can prefer entries from the current search.
    """

    __slots__ = (
        "_bucket_mask",
        "_bucket_size",
        "_buckets",
        "_capacity",
        "_generation",
        "_hits",
        "_misses",
        "_size",
        "_stores",
    )

    def __init__(self, capacity: int = 256, *, bucket_size: int = DEFAULT_BUCKET_SIZE) -> None:
        """Create a table holding at most ``capacity`` entries in ``bucket_size`` buckets."""
        if capacity < 1:
            raise ValueError("capacity must be positive")
        if bucket_size < 1:
            raise ValueError("bucket_size must be positive")
        self._capacity = capacity
        self._bucket_size = min(bucket_size, capacity)
        bucket_count = 1
        while bucket_count * 2 <= max(1, capacity // self._bucket_size):
            bucket_count *= 2
        self._bucket_mask = bucket_count - 1
        self._buckets: dict[int, list[TTEntry]] = {}
        self._size = 0
        self._stores = 0
        self._hits = 0
        self._misses = 0
        self._generation = 0

    @classmethod
    def from_megabytes(
        cls,
        megabytes: float,
        *,
        bytes_per_entry: int = DEFAULT_BYTES_PER_ENTRY,
        bucket_size: int = DEFAULT_BUCKET_SIZE,
    ) -> TranspositionTable:
        """Build a table sized from a megabyte budget (entries are not preallocated)."""
        if bytes_per_entry < 1:
            raise ValueError("bytes_per_entry must be positive")
        entries = max(1, int(megabytes * 1024 * 1024 / bytes_per_entry))
        return cls(capacity=entries, bucket_size=bucket_size)

    @property
    def size(self) -> int:
        """Number of live entries."""
        return self._size

    @property
    def capacity(self) -> int:
        """Maximum number of live entries."""
        return self._capacity

    @property
    def stats(self) -> tuple[int, int, int]:
        """``(stores, hits, misses)`` since construction."""
        return (self._stores, self._hits, self._misses)

    @property
    def generation(self) -> int:
        """Current aging generation."""
        return self._generation

    def new_search(self) -> None:
        """Advance the generation; called once per search."""
        self._generation += 1

    def _bucket(self, key: int) -> list[TTEntry]:
        """Return the entry list for ``key``'s bucket, creating it on demand."""
        return self._buckets.setdefault(key & self._bucket_mask, [])

    def _find(self, key: int) -> TTEntry | None:
        """Return the deepest entry stored under ``key``, or ``None``."""
        best: TTEntry | None = None
        for entry in self._bucket(key):
            if entry.key == key and (best is None or entry.depth > best.depth):
                best = entry
        return best

    def probe(self, key: int) -> TTEntry | None:
        """Return the deepest entry for ``key`` regardless of depth, without statistics."""
        return self._find(key)

    def lookup(self, key: int, depth: int) -> TTEntry | None:
        """Return the deepest stored entry for ``key`` when it is at least ``depth`` plies deep."""
        entry = self._find(key)
        if entry is not None and entry.depth >= depth:
            self._hits += 1
            return entry
        self._misses += 1
        return None

    def store(self, entry: TTEntry) -> None:
        """Insert an entry, replacing the oldest/shallowest entry when needed."""
        if entry.generation == 0:
            entry = replace(entry, generation=self._generation)
        bucket = self._bucket(entry.key)
        for index, existing in enumerate(bucket):
            if existing.key == entry.key:
                if entry.depth >= existing.depth or entry.generation > existing.generation:
                    bucket[index] = entry
                self._stores += 1
                return
        if len(bucket) < self._bucket_size:
            bucket.append(entry)
            self._size += 1
        else:
            victim = min(
                range(len(bucket)),
                key=lambda index: (bucket[index].generation, bucket[index].depth),
            )
            bucket[victim] = entry
        self._stores += 1
        if self._size > self._capacity:
            self._evict_one()

    def _evict_one(self) -> None:
        """Drop the globally oldest, shallowest entry once capacity is exceeded."""
        oldest: tuple[int, int] | None = None
        victim: tuple[int, int] | None = None
        for bucket_key, bucket in self._buckets.items():
            for index, entry in enumerate(bucket):
                rank = (entry.generation, entry.depth)
                if oldest is None or rank < oldest:
                    oldest = rank
                    victim = (bucket_key, index)
        if victim is not None:
            bucket_key, index = victim
            self._buckets[bucket_key].pop(index)
            self._size -= 1

    def clear(self) -> None:
        """Drop every entry and reset statistics and aging."""
        self._buckets.clear()
        self._size = 0
        self._stores = 0
        self._hits = 0
        self._misses = 0
        self._generation = 0


class ArrayTranspositionTable:
    """Fixed-slot transposition table with the same interface as the bucketed one.

    Slots are preallocated, so a search never pays for dictionary growth. Each
    bucket owns a contiguous run of slots; a full bucket replaces its oldest,
    shallowest entry. This is the array-backed variant of plan item 3, kept
    behind the same ``probe``/``lookup``/``store`` contract so the two can be
    measured against each other.
    """

    __slots__ = (
        "_bucket_mask",
        "_bucket_size",
        "_capacity",
        "_generation",
        "_hits",
        "_misses",
        "_size",
        "_slots",
        "_stores",
    )

    def __init__(self, capacity: int = 256, *, bucket_size: int = DEFAULT_BUCKET_SIZE) -> None:
        """Preallocate slots for roughly ``capacity`` entries in fixed buckets."""
        if capacity < 1:
            raise ValueError("capacity must be positive")
        if bucket_size < 1:
            raise ValueError("bucket_size must be positive")
        self._bucket_size = min(bucket_size, capacity)
        bucket_count = 1
        while bucket_count * 2 <= max(1, capacity // self._bucket_size):
            bucket_count *= 2
        self._bucket_mask = bucket_count - 1
        self._capacity = bucket_count * self._bucket_size
        self._slots: list[TTEntry | None] = [None] * self._capacity
        self._size = 0
        self._stores = 0
        self._hits = 0
        self._misses = 0
        self._generation = 0

    @classmethod
    def from_megabytes(
        cls,
        megabytes: float,
        *,
        bytes_per_entry: int = DEFAULT_BYTES_PER_ENTRY,
        bucket_size: int = DEFAULT_BUCKET_SIZE,
    ) -> ArrayTranspositionTable:
        """Build a table sized from a megabyte budget."""
        if bytes_per_entry < 1:
            raise ValueError("bytes_per_entry must be positive")
        entries = max(1, int(megabytes * 1024 * 1024 / bytes_per_entry))
        return cls(capacity=entries, bucket_size=bucket_size)

    @property
    def size(self) -> int:
        """Number of occupied slots."""
        return self._size

    @property
    def capacity(self) -> int:
        """Number of preallocated slots."""
        return self._capacity

    @property
    def stats(self) -> tuple[int, int, int]:
        """``(stores, hits, misses)`` since construction."""
        return (self._stores, self._hits, self._misses)

    @property
    def generation(self) -> int:
        """Current aging generation."""
        return self._generation

    def new_search(self) -> None:
        """Advance the generation; called once per search."""
        self._generation += 1

    def _start(self, key: int) -> int:
        """Index of the first slot in ``key``'s bucket."""
        return (key & self._bucket_mask) * self._bucket_size

    def _find(self, key: int) -> TTEntry | None:
        """Return the deepest entry stored under ``key``, or ``None``."""
        best: TTEntry | None = None
        start = self._start(key)
        for index in range(start, start + self._bucket_size):
            entry = self._slots[index]
            if (
                entry is not None
                and entry.key == key
                and (best is None or entry.depth > best.depth)
            ):
                best = entry
        return best

    def probe(self, key: int) -> TTEntry | None:
        """Return the deepest entry for ``key`` regardless of depth, without statistics."""
        return self._find(key)

    def lookup(self, key: int, depth: int) -> TTEntry | None:
        """Return the deepest stored entry for ``key`` when it is at least ``depth`` plies deep."""
        entry = self._find(key)
        if entry is not None and entry.depth >= depth:
            self._hits += 1
            return entry
        self._misses += 1
        return None

    def store(self, entry: TTEntry) -> None:
        """Insert an entry, replacing the oldest/shallowest slot when the bucket is full."""
        if entry.generation == 0:
            entry = replace(entry, generation=self._generation)
        start = self._start(entry.key)
        victim: int | None = None
        victim_rank: tuple[int, int] | None = None
        for index in range(start, start + self._bucket_size):
            existing = self._slots[index]
            if existing is None:
                self._slots[index] = entry
                self._size += 1
                self._stores += 1
                return
            if existing.key == entry.key:
                if entry.depth >= existing.depth or entry.generation > existing.generation:
                    self._slots[index] = entry
                self._stores += 1
                return
            rank = (existing.generation, existing.depth)
            if victim_rank is None or rank < victim_rank:
                victim = index
                victim_rank = rank
        if victim is not None:
            self._slots[victim] = entry
        self._stores += 1

    def clear(self) -> None:
        """Drop every entry and reset statistics and aging."""
        self._slots = [None] * self._capacity
        self._size = 0
        self._stores = 0
        self._hits = 0
        self._misses = 0
        self._generation = 0
