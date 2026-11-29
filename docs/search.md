# Search

> **Status:** generated from the parameter registry and presets; regenerate rather than edit.

The promise is "how long to examine, and how" — so search is a
first-class, inspectable subsystem, not a settings dialog
([ADR-0002](adr/0002-hybrid-engine-federation.md)).

## Parameters

| Name | Type | Default | Min | Max | Step | Tier | Determinism | Restart required | Documentation |
|------|------|--------|-----|-----|------|------|-------------|----------------|----------------|
| `search.aspiration` | bool | true | - | - | 1 | intermediate | always | False | Search each deepening pass inside a narrow aspiration window. |
| `search.aspiration_delta` | float | 50 | 10 | 500 | 10 | intermediate | always | False | Initial aspiration half-window in centipawns. |
| `search.check_extension` | bool | true | - | - | 1 | intermediate | always | False | Extend the search by one ply when the side to move is in check. |
| `search.contempt` | float | 0 | -1000 | 1000 | 10 | intermediate | always | False | Draw contempt in centipawns from the side-to-move perspective. |
| `search.delta_prune` | bool | true | - | - | 1 | basic | always | False | Enable quiescence delta pruning (Basic tier, deterministic). |
| `search.draw_detection` | bool | true | - | - | 1 | basic | always | False | Detect repetition, the fifty-move rule and insufficient material. |
| `search.futility` | bool | true | - | - | 1 | intermediate | always | False | Futility pruning at depth one when far below alpha. |
| `search.hash_mb` | int | 256 | 16 | 1024 | 16 | basic | always | True | Transposition-table size in megabytes. |
| `search.lmp` | bool | true | - | - | 1 | intermediate | always | False | Late-move pruning of quiet moves at shallow depth. |
| `search.lmr` | bool | true | - | - | 1 | intermediate | always | False | Late-move reductions for quiet moves after the first few. |
| `search.mate_distance` | bool | true | - | - | 1 | basic | always | False | Mate-distance pruning using the current ply. |
| `search.max_depth` | int | 32 | 1 | 100 | 1 | intermediate | always | False | Maximum search depth (1-100); limits can only lower it. |
| `search.move_overhead_ms` | float | 0 | 0 | 5000 | 1 | basic | always | False | Latency allowance added to the hard deadline. |
| `search.multipv` | int | 1 | 1 | 32 | 1 | intermediate | always | False | Number of principal variations reported. |
| `search.null_move` | bool | true | - | - | 1 | intermediate | always | False | Use null-move pruning outside the principal variation. |
| `search.pvs` | bool | true | - | - | 1 | intermediate | always | False | Use principal-variation search with zero-window re-search. |
| `search.qsearch_checks` | bool | true | - | - | 1 | basic | always | False | Search quiet checks near the quiescence horizon so quiet mates are seen. |
| `search.razoring` | bool | true | - | - | 1 | experimental | always | False | Drop directly into quiescence when static evaluation is far below alpha. |
| `search.see_pruning` | bool | true | - | - | 1 | experimental | always | False | Prune losing captures at shallow depth using SEE. |
| `search.singular_extensions` | bool | true | - | - | 1 | experimental | always | False | Reserved experimental singular-extension switch; disabled by default. |
| `search.soft_hard_ratio` | float | 0.75 | 0.1 | 1 | 0.05 | intermediate | always | False | Fraction of the time budget spent before the soft stop. |
| `search.threads` | int | 1 | 1 | 16 | 1 | basic | hardware_dependent | True | Worker threads; 1 keeps the default node-deterministic search. |

## Presets

| Preset | Movetime (ms) | Max depth | Mode |
|--------|---------------|-----------|------|
| `fast` | 300 | 4 | `time_best` |
| `balanced` | 3000 | 8 | `time_best` |
| `deep` | none | 16 | `node_deterministic` |
| `proof` | none | 20 | `proof` |
| `analysis` | 5000 | 64 | `time_best` |
| `experiment` | none | 12 | `node_deterministic` |

## Reproducibility

- `always` — depth and node limit.
- `time_dependent` — movetime.
- `hardware_dependent` — threads, SIMD paths, GPU inference.

The UI shows a **Reproducible** badge only when the active combination is
deterministic, and reproducibility records state which parameters prevent
replay of a search.

## Related

- [Position API](position-api.md) — the rules core this engine searches.
- [ADR-0002](adr/0002-hybrid-engine-federation.md) — the hybrid engine contract.
