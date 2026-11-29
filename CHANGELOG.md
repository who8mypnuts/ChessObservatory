# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Phase 1: rules core. The package can now represent, generate, edit, parse and
serialise chess positions without a runtime chess dependency.

### Added

- Bitboard rules core in `chess_observatory.core`: squares, pieces, packed moves,
  immutable `Position`, incremental Zobrist hashing, slider/leaper attacks, the
  full `AttackMap` (attackers, pins, checks, discovered checks, x-ray, safe
  squares), SEE, and a `BoardView` shared by immutable and mutable boards.
- Legal move generation for every piece type, castling, en passant and
  promotions, with a direct legality filter (checkers, pin rays, king-danger
  mask); `perft` and `perft_divide`.
- Mutable `Board` with make/unmake, incremental keys and optional full
  re-validation.
- Counterfactual edit primitives returning a `LegalityReport` that names every
  relaxed rule; experimental positions remain first-class.
- Strict and permissive FEN parsing with precise errors, and canonical emission
  that normalises the en-passant field.
- Canonical SAN generation and a tolerant parser.
- Immutable PGN model with headers, comments, NAGs, nested RAVs, clock/eval
  annotations, encoding handling, streaming reader and canonical emitter.
- Differential harness against `python-chess` (`tools/differential.py`, 2k games
  in CI, 100k locally) and a recorded performance baseline
  (`tools/bench_core.py`, `tests/bench/baseline.json`).
- Phase 1 test suites: perft (six published positions), random-game
  differential, FEN/SAN/PGN round-trips, edits, attack maps, Zobrist, and the
  make/unmake invariants.

### Changed

- `InvalidSanError` added to the error taxonomy (`core.invalid_san`).
- `docs/position-api.md` is now the landed, frozen core contract.

### Phase 2 — The Own Engine

The first-party search engine is real: it plays, proves mates, exposes every
knob, and speaks UCI. The parameter registry is the single source of truth for
the CLI, the UCI `setoption` list, UI control metadata, and `docs/search.md`.

#### Added

- `search/engine.py`: negamax/PVS with alpha-beta, aspiration windows, MultiPV,
  principal-variation extraction, mate scores with distance pruning, draw
  detection (repetition, fifty-move, insufficient material), and quiescence with
  delta pruning and optional quiet checks.
- `search/tt.py`: transposition table with buckets, bound flags, aging, a size
  cap, and ply-relative mate-score storage, plus a preallocated array-backed
  variant behind the same interface; both are measured by the search bench.
- `search/ordering.py`: TT move, MVV-LVA, promotions, killers, history,
  countermoves, and SEE ordering.
- `search/params.py`: 22-parameter registry with metadata, validation and
  round-trip tests; `docs/search.md` is generated from it.
- `search/limits.py`: `SearchLimits` with soft/hard deadlines, move overhead,
  node and depth caps.
- `search/presets.py`: `fast`, `balanced`, `deep`, `proof`, `analysis`, and
  `experiment` presets, including proof-mode overrides.
- `search/parallel.py`: deterministic parallel root splitting with a stable
  equal-depth merge.
- `search/trace.py`: bounded per-depth trace with seldepth, branching, TT hit
  rate, cutoff counts, PV changes, elapsed time and abort state.
- `uci/server.py` and the `chess-obs uci` command: UCI handshake, `go` limits,
  and `setoption` for every registered parameter.
- `ui/settings.py`: UI control metadata derived from the same registry.
- `chess-obs search` with `--fen`, `--preset`, `--depth`, `--movetime`,
  `--nodes`, `--multipv`, `--param` and `--json`.
- Test gates: mates in 1–5, a 300-position labelled tactical suite (stratified
  30-position sample by default, full suite with `CHESS_OBS_TACTICAL_FULL=1`),
  in-process and cross-process determinism, parallel-merge stability, UCI
  protocol, UI settings coverage, and a depth-6 stress runner.
- `tools/generate_tactical_suite.py` (deterministic, `--check`-able oracle) and
  `tools/stress_search.py` (process-parallel, deterministic merge).

#### Fixed

- Preset import defect and proof mode that still enabled heuristic pruning.
- Inverted transposition-table bounds, ignored `SearchLimits`, hardcoded depth,
  hash-size misuse, and unused ordering heuristics.
- Missing draw and root-terminal handling.
- False mate reports from unadjusted TT mate scores; mate scores are now
  ply-adjusted on store and probe.
- Missed quiet mates at the horizon; quiescence now searches quiet checks.
- Boolean parameters now accept `true`/`false` words in `--param` and
  `setoption`; integer and non-finite values are rejected instead of silently
  accepted.
- `ParamRegistry.from_dict` now preserves parameter metadata, so a round-trip no
  longer turns booleans into integers or loses ranges and docs.
- Parallel root splitting now carries registry overrides into workers instead
  of silently falling back to defaults.
- `docs/search.md` is now checked against the registry, so generated parameter
  documentation cannot drift.

#### Changed

- `search()` keeps its `(score, line)` contract; `search_root()`,
  `search_move()`, `iterative_search()` and `SearchResult` are the richer API.

## [0.1.0.dev0] — 2026-11-23

Phase 0: foundations and guardrails. No chess logic yet; the point is that every
later phase inherits a green, tested, documented base.

### Added

- `uv` project (Python 3.14, `src/` layout, hatchling) with runtime, `[jit]`,
  `[ml]`, `[train]`, `[gpu]`, `[ann]` extras and a contributor dependency group.
- `chess-obs` CLI: `doctor`, `config show|path`, `ui`, `version`, plus
  `--config` and `--set` overrides.
- `setup.sh`: Linux/Python/uv/Qt detection, optional uv install, `uv sync`,
  verification, and the launch command. Modes: `--check`, `--with-*`, `--all`,
  `--run`, `-y`.
- Error taxonomy with stable codes and actionable hints.
- Layered configuration (defaults → TOML → environment → CLI) with provenance,
  validation and a tested v0→v1 migration.
- Canonical JSON serialization with strict typed dataclass decoding.
- Rotating file plus console logging, safe to configure twice.
- `chess-obs doctor`: guarded checks for OS, Python, package, PySide6, numpy,
  pyarrow, display, config/data/log/store directories, reference engines and the
  asset ledger; human and JSON output.
- Minimal Qt main window that opens offscreen and via `chess-obs ui`.
- Test layers: unit, property, differential (wired, awaiting Phase 1), UI,
  benchmark, plus architectural guards for imports, assets and docs.
- Continuous integration: lint, shellcheck, mypy strict, unit, property,
  differential, UI (offscreen), benchmark smoke, docs freshness, import graph,
  and a `NUMBA_DISABLE_JIT=1` leg.
- Documentation: architecture, position API, search, metrics, models, themes,
  user guide, gallery policy, and ADR-0001 … ADR-0020.

### Notes

- Import graph is enforced: Qt only in `ui/`; `python-chess` and `networkx` are
  test-only; future `numba`, `torch` and `onnxruntime` have fixed boundaries.
- All 20 theme packs and the designed workspace arrive in Phase 6.
