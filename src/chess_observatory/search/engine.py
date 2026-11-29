"""Own engine: negamax/PVS, alpha-beta, qsearch, mate scores, draws, PVs (Phase 2)."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from threading import Event

from chess_observatory.core.attacks import in_check, see_ge
from chess_observatory.core.make import Board
from chess_observatory.core.movegen import generate_legal
from chess_observatory.core.moves import MoveFlags, move_flags, move_is_promotion
from chess_observatory.core.pieces import Color, PieceType
from chess_observatory.core.position import BoardView
from chess_observatory.core.squares import Square, file_of
from chess_observatory.core.zobrist import EP_FILE_KEYS, SIDE_KEY
from chess_observatory.search.draws import is_draw as draw_rules
from chess_observatory.search.limits import Deadline, SearchLimits
from chess_observatory.search.ordering import order_moves
from chess_observatory.search.params import ParamRegistry
from chess_observatory.search.trace import DepthRecord, SearchTrace
from chess_observatory.search.tt import Bound, TranspositionTable, TTEntry

MATE_SCORE = 1_000_000.0
MATE_THRESHOLD = MATE_SCORE - 10_000.0
MAX_PLY = 128
MAX_EXTENSIONS = 8
MAX_QS_CHECKS_PLY = 6


class SearchMode(StrEnum):
    """Determinism contract for a search run."""

    NODE_DETERMINISTIC = "node_deterministic"
    TIME_BEST = "time_best"
    PROOF = "proof"


class SearchStopped(Exception):
    """Raised internally when cancellation, a node cap or a deadline is hit."""


@dataclass(frozen=True, slots=True)
class SearchContext:
    """Everything a bounded search needs from its surroundings."""

    limits: SearchLimits
    tt: TranspositionTable
    evaluate: Callable[[BoardView], float]
    is_draw: Callable[[BoardView], bool] | None = None
    max_depth: int = 0
    delta_prune: bool = True
    qsearch_checks: bool = True
    trace: SearchTrace | None = None
    pvs: bool = True
    aspiration: bool = True
    aspiration_delta: float = 50.0
    null_move: bool = True
    lmr: bool = True
    lmp: bool = True
    futility: bool = True
    razoring: bool = True
    see_pruning: bool = True
    check_extension: bool = True
    singular_extensions: bool = False
    mate_distance: bool = True
    draw_detection: bool = True
    contempt: float = 0.0
    multipv: int = 1
    mode: SearchMode = SearchMode.NODE_DETERMINISTIC
    cancel: Event | None = None
    deadline: Deadline | None = None
    nodes_limit: int = 0
    started_ms: float = field(default_factory=lambda: time.monotonic() * 1000.0)
    path: list[int] = field(default_factory=list)
    history_keys: tuple[int, ...] = ()
    killers: list[list[int]] = field(default_factory=lambda: [[] for _ in range(MAX_PLY)])
    history: dict[int, int] = field(default_factory=dict)
    countermoves: dict[int, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PVLine:
    """One ranked principal variation."""

    rank: int
    score: float
    pv: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class SearchResult:
    """Complete, inspectable result of one iterative search."""

    score: float
    bound: Bound
    pv: tuple[int, ...]
    depth: int
    seldepth: int
    nodes: int
    nps: float
    elapsed_ms: float
    tt_stats: tuple[int, int, int]
    cutoffs: int
    pv_changes: int
    effort: str
    aborted: bool
    lines: tuple[PVLine, ...]

    @property
    def best_move(self) -> int | None:
        """The first move of the best line, or ``None`` when there is no line."""
        return self.pv[0] if self.pv else None


def _now_ms() -> float:
    """Monotonic clock in milliseconds, used for every search deadline."""
    return time.monotonic() * 1000.0


def _stopped(ctx: SearchContext, *, soft: bool = False) -> bool:
    """Whether a hard limit (or the soft one when requested) has been hit."""
    if ctx.cancel is not None and ctx.cancel.is_set():
        return True
    if ctx.nodes_limit > 0 and ctx.trace is not None and ctx.trace.nodes >= ctx.nodes_limit:
        return True
    if ctx.deadline is not None:
        now = _now_ms()
        if now >= (ctx.deadline.soft if soft else ctx.deadline.hard):
            return True
    return False


def _check_stop(ctx: SearchContext) -> None:
    """Abort the search by raising :class:`SearchStopped` once a limit is hit."""
    if _stopped(ctx):
        raise SearchStopped


def _draw_score(ctx: SearchContext) -> float:
    """Score reported for a drawn position, adjusted by contempt."""
    return -ctx.contempt


def _is_draw(board: Board, ctx: SearchContext) -> bool:
    """Whether ``board`` is a draw by rule, injected hook, or detection flag."""
    if ctx.is_draw is not None and ctx.is_draw(board):
        return True
    if not ctx.draw_detection:
        return False
    return draw_rules(
        board,
        board.key,
        path=ctx.path,
        history_keys=ctx.history_keys,
    )


def _killers_for(ctx: SearchContext, ply: int) -> Sequence[int]:
    """Killer moves recorded at ``ply``, or an empty tuple past the horizon."""
    if 0 <= ply < len(ctx.killers):
        return ctx.killers[ply]
    return ()


def _record_cutoff(ctx: SearchContext, move: int, depth: int, ply: int, prev_move: int) -> None:
    """Update killer, history, and countermove tables after a beta cutoff."""
    if move_flags(move) & (MoveFlags.CAPTURE | MoveFlags.PROMOTION):
        return
    if 0 <= ply < len(ctx.killers):
        bucket = ctx.killers[ply]
        if move in bucket:
            bucket.remove(move)
        bucket.insert(0, move)
        del bucket[2:]
    ctx.history[move] = min(1_000_000, ctx.history.get(move, 0) + depth * depth)
    if prev_move:
        ctx.countermoves[prev_move] = move


def _has_non_pawn_material(board: Board, color: Color) -> bool:
    """Whether ``color`` has a knight, bishop, rook, or queen on the board."""
    return any(
        board.pieces(color, piece_type)
        for piece_type in (PieceType.KNIGHT, PieceType.BISHOP, PieceType.ROOK, PieceType.QUEEN)
    )


def _make_null(board: Board) -> tuple[Color, Square | None, int, int, int]:
    """Play a null move and return the state needed by :func:`_unmake_null`."""
    state = (board.side, board.ep, board.key, board.halfmove, board.fullmove)
    board.key ^= SIDE_KEY
    if board.ep is not None:
        board.key ^= EP_FILE_KEYS[file_of(board.ep)]
    board.ep = None
    board.halfmove += 1
    if board.side is Color.BLACK:
        board.fullmove += 1
    board.side = board.side.opposite
    return state


def _unmake_null(board: Board, state: tuple[Color, Square | None, int, int, int]) -> None:
    """Restore the board fields captured by :func:`_make_null`."""
    board.side, board.ep, board.key, board.halfmove, board.fullmove = state


def _score_to_tt(value: float, ply: int) -> float:
    """Convert a mate score to its TT-relative form (distance from this node)."""
    if value >= MATE_THRESHOLD:
        return value + ply
    if value <= -MATE_THRESHOLD:
        return value - ply
    return value


def _score_from_tt(value: float, ply: int) -> float:
    """Convert a TT-relative mate score back to an absolute root-ply score."""
    if value >= MATE_THRESHOLD:
        return value - ply
    if value <= -MATE_THRESHOLD:
        return value + ply
    return value


def _store_tt(
    ctx: SearchContext,
    *,
    key: int,
    depth: int,
    ply: int,
    alpha_original: float,
    beta_original: float,
    best: float,
    move: int | None = None,
) -> None:
    """Store a bound (upper, lower, or exact) in the transposition table."""
    if best <= alpha_original:
        flag = Bound.UPPER
    elif best >= beta_original:
        flag = Bound.LOWER
    else:
        flag = Bound.EXACT
    ctx.tt.store(TTEntry(key=key, depth=depth, flag=flag, value=_score_to_tt(best, ply), move=move))


def qsearch(
    board: Board,
    alpha: float,
    beta: float,
    ply: int,
    ctx: SearchContext,
    prev_move: int = 0,
) -> float:
    """Quiescence search with stand pat, checks, draw detection and SEE pruning."""
    _check_stop(ctx)
    if _is_draw(board, ctx):
        return _draw_score(ctx)
    if ply >= MAX_PLY:
        return ctx.evaluate(board)
    if ctx.trace is not None:
        ctx.trace.nodes += 1
        ctx.trace.leaf_evals += 1
        ctx.trace.seldepth = max(ctx.trace.seldepth, ply)

    if ctx.mate_distance:
        alpha = max(alpha, -MATE_SCORE + ply)
        beta = min(beta, MATE_SCORE - ply - 1)
        if alpha >= beta:
            return alpha

    tt_entry = ctx.tt.lookup(board.key, 0)
    if tt_entry is not None and tt_entry.flag is Bound.EXACT:
        return _score_from_tt(tt_entry.value, ply)

    in_check_now = in_check(board)
    stand_pat = ctx.evaluate(board)
    if not in_check_now:
        if stand_pat >= beta:
            _store_tt(
                ctx,
                key=board.key,
                depth=0,
                ply=ply,
                alpha_original=alpha,
                beta_original=beta,
                best=stand_pat,
            )
            return stand_pat
        if stand_pat > alpha:
            alpha = stand_pat

    moves = list(generate_legal(board))
    if not moves:
        return -MATE_SCORE + ply if in_check_now else 0.0

    tt_move = tt_entry.move if tt_entry is not None else None
    ordered = order_moves(
        board,
        moves,
        tt_move=tt_move,
        killers=_killers_for(ctx, ply),
        history=ctx.history,
        countermoves=ctx.countermoves,
    )
    alpha_original = alpha
    beta_original = beta
    best = float("-inf")
    for move in ordered:
        flags = move_flags(move)
        quiet = not move_is_promotion(move) and not (flags & MoveFlags.CAPTURE)
        capture = bool(flags & MoveFlags.CAPTURE)

        # In check every evasion is searched. Out of check, search captures,
        # promotions and (near the horizon) quiet checks, so a mate that ends
        # in a quiet check is still seen by quiescence.
        if quiet and not in_check_now and not (ctx.qsearch_checks and ply < MAX_QS_CHECKS_PLY):
            continue

        delta_ok = True
        see_ok = True
        if capture:
            delta_ok = see_ge(board, move, int(alpha - stand_pat))
            see_ok = see_ge(board, move, 0)

        parent_key = board.key
        board.make(move)
        gives_check = in_check(board)
        if quiet and not in_check_now and not gives_check:
            board.unmake()
            continue
        if capture and not gives_check:
            if ctx.delta_prune and not delta_ok:
                board.unmake()
                continue
            if ctx.see_pruning and not see_ok:
                board.unmake()
                continue

        ctx.path.append(parent_key)
        try:
            score = -qsearch(board, -beta, -alpha, ply + 1, ctx, prev_move=move)
        finally:
            ctx.path.pop()
            board.unmake()

        if score > best:
            best = score
        if best > alpha:
            alpha = best
        if alpha >= beta:
            if ctx.trace is not None:
                ctx.trace.cutoffs += 1
            _record_cutoff(ctx, move, 0, ply, prev_move)
            break
    if best == float("-inf"):
        best = stand_pat if not in_check_now else -MATE_SCORE + ply
    _store_tt(
        ctx,
        key=board.key,
        depth=0,
        ply=ply,
        alpha_original=alpha_original,
        beta_original=beta_original,
        best=best,
    )
    return best


def _node(
    board: Board,
    alpha: float,
    beta: float,
    depth: int,
    ply: int,
    ctx: SearchContext,
    prev_move: int = 0,
    is_pv: bool = True,
) -> tuple[float, list[int]]:
    """Negamax alpha-beta/PVS with TT, pruning, extensions and PV extraction."""
    _check_stop(ctx)
    if _is_draw(board, ctx):
        return (_draw_score(ctx), [])
    if ctx.trace is not None:
        ctx.trace.nodes += 1
        ctx.trace.seldepth = max(ctx.trace.seldepth, ply)
    if depth <= 0 and ctx.trace is not None:
        ctx.trace.leaf_evals += 1

    if ctx.mate_distance:
        alpha = max(alpha, -MATE_SCORE + ply)
        beta = min(beta, MATE_SCORE - ply - 1)
        if alpha >= beta:
            return (alpha, [])

    in_check_now = in_check(board)
    if ctx.check_extension and in_check_now and depth < ctx.max_depth + MAX_EXTENSIONS:
        depth += 1

    tt_entry = ctx.tt.lookup(board.key, depth)
    if tt_entry is not None:
        tt_value = _score_from_tt(tt_entry.value, ply)
        if tt_entry.flag is Bound.EXACT:
            return (tt_value, [])
        if tt_entry.flag is Bound.LOWER:
            if tt_value >= beta:
                return (tt_value, [])
            if tt_value > alpha:
                alpha = tt_value
        else:
            if tt_value <= alpha:
                return (tt_value, [])
            if tt_value < beta:
                beta = tt_value

    if depth <= 0:
        return (qsearch(board, alpha, beta, ply, ctx, prev_move=prev_move), [])

    moves = list(generate_legal(board))
    if not moves:
        return ((-MATE_SCORE + ply) if in_check_now else 0.0, [])

    static_eval = ctx.evaluate(board)
    if (
        ctx.razoring
        and not is_pv
        and not in_check_now
        and depth == 1
        and static_eval + 300.0 <= alpha
    ):
        return (qsearch(board, alpha, beta, ply, ctx, prev_move=prev_move), [])

    if (
        ctx.null_move
        and not is_pv
        and not in_check_now
        and depth >= 3
        and static_eval >= beta
        and _has_non_pawn_material(board, board.side)
    ):
        state = _make_null(board)
        try:
            score, _line = _node(
                board,
                -beta,
                -beta + 1.0,
                depth - 3,
                ply + 1,
                ctx,
                prev_move=0,
                is_pv=False,
            )
            score = -score
        finally:
            _unmake_null(board, state)
        if score >= beta:
            return (beta, [])

    tt_move = tt_entry.move if tt_entry is not None else None
    ordered = order_moves(
        board,
        moves,
        tt_move=tt_move,
        killers=_killers_for(ctx, ply),
        history=ctx.history,
        countermoves=ctx.countermoves,
        see_order_bonus=1000.0,
    )
    alpha_original = alpha
    beta_original = beta
    best = float("-inf")
    best_move: int | None = None
    best_line: list[int] = []
    quiet_count = 0
    searched = False

    for move_index, move in enumerate(ordered):
        flags = move_flags(move)
        quiet = not move_is_promotion(move) and not (flags & MoveFlags.CAPTURE)
        capture = bool(flags & MoveFlags.CAPTURE)

        if quiet:
            quiet_count += 1
            if ctx.lmp and depth <= 3 and not in_check_now and quiet_count > 3 + depth * depth:
                continue
            if ctx.futility and depth == 1 and not in_check_now and static_eval + 150.0 <= alpha:
                continue
        if ctx.see_pruning and capture and depth <= 2 and not see_ge(board, move, -100):
            continue

        new_depth = depth - 1
        reduced = False
        if ctx.lmr and depth >= 3 and quiet and move_index >= 3 and not in_check_now:
            reduction = 1 + int(move_index >= 6) + int(depth >= 6)
            new_depth = max(0, new_depth - reduction)
            reduced = True

        parent_key = board.key
        board.make(move)
        ctx.path.append(parent_key)
        try:
            if move_index == 0 or not ctx.pvs or reduced:
                score, line = _node(
                    board,
                    -beta,
                    -alpha,
                    new_depth,
                    ply + 1,
                    ctx,
                    prev_move=move,
                    is_pv=is_pv and move_index == 0,
                )
                score = -score
            else:
                score, line = _node(
                    board,
                    -alpha - 1.0,
                    -alpha,
                    new_depth,
                    ply + 1,
                    ctx,
                    prev_move=move,
                    is_pv=False,
                )
                score = -score
                if alpha < score < beta:
                    score, line = _node(
                        board,
                        -beta,
                        -alpha,
                        new_depth,
                        ply + 1,
                        ctx,
                        prev_move=move,
                        is_pv=is_pv,
                    )
                    score = -score
            if reduced and score > alpha:
                score, line = _node(
                    board,
                    -beta,
                    -alpha,
                    depth - 1,
                    ply + 1,
                    ctx,
                    prev_move=move,
                    is_pv=is_pv,
                )
                score = -score
        finally:
            ctx.path.pop()
            board.unmake()

        searched = True
        if score > best:
            best = score
            best_move = move
            best_line = [move, *line]
        if best > alpha:
            alpha = best
        if alpha >= beta:
            if ctx.trace is not None:
                ctx.trace.cutoffs += 1
            _record_cutoff(ctx, move, depth, ply, prev_move)
            break

    if not searched:
        return (qsearch(board, alpha, beta, ply, ctx, prev_move=prev_move), [])

    _store_tt(
        ctx,
        key=board.key,
        depth=depth,
        ply=ply,
        alpha_original=alpha_original,
        beta_original=beta_original,
        best=best,
        move=best_move,
    )
    return (best, best_line)


def negamax(
    board: Board, alpha: float, beta: float, depth: int, ply: int, ctx: SearchContext
) -> float:
    """Negamax alpha-beta score for the side to move; ``board`` must be mutable."""
    return _node(board, alpha, beta, depth, ply, ctx)[0]


def _root_child(
    board: Board,
    ctx: SearchContext,
    move: int,
    depth: int,
    alpha: float,
    beta: float,
    *,
    is_pv: bool,
) -> tuple[float, list[int]]:
    """Search one root move and return its score from the root's perspective."""
    parent_key = board.key
    board.make(move)
    ctx.path.append(parent_key)
    try:
        score, line = _node(
            board,
            -beta,
            -alpha,
            max(depth - 1, 0),
            1,
            ctx,
            prev_move=move,
            is_pv=is_pv,
        )
        return (-score, line)
    finally:
        ctx.path.pop()
        board.unmake()


def search_move(
    board: Board,
    ctx: SearchContext,
    move: int,
    *,
    depth: int | None = None,
    alpha: float = float("-inf"),
    beta: float = float("inf"),
) -> tuple[float, list[int]]:
    """Search one root move and return its score and line from the root perspective."""
    node_depth = ctx.max_depth if depth is None else depth
    score, line = _root_child(board, ctx, move, node_depth, alpha, beta, is_pv=True)
    return (score, [move, *line])


def search_root(
    board: Board,
    ctx: SearchContext,
    *,
    root_moves: Sequence[int] | None = None,
    depth: int | None = None,
    multipv: int | None = None,
    alpha: float = float("-inf"),
    beta: float = float("inf"),
) -> list[tuple[float, list[int]]]:
    """Root search returning ranked ``(score, line)`` pairs."""
    moves = list(root_moves) if root_moves is not None else list(generate_legal(board))
    node_depth = ctx.max_depth if depth is None else depth
    if not moves:
        return [((-MATE_SCORE) if in_check(board) else 0.0, [])]

    tt_entry = ctx.tt.probe(board.key)
    ordered = order_moves(
        board,
        moves,
        tt_move=tt_entry.move if tt_entry is not None else None,
        killers=_killers_for(ctx, 0),
        history=ctx.history,
        countermoves=ctx.countermoves,
        see_order_bonus=1000.0,
    )
    count = max(1, multipv if multipv is not None else ctx.multipv)
    results: list[tuple[float, list[int]]] = []
    alpha_cur = alpha

    for index, move in enumerate(ordered):
        if index == 0 or count > 1 or not ctx.pvs:
            score, line = _root_child(board, ctx, move, node_depth, alpha_cur, beta, is_pv=True)
        else:
            score, line = _root_child(
                board,
                ctx,
                move,
                node_depth,
                alpha_cur,
                alpha_cur + 1.0,
                is_pv=False,
            )
            if alpha_cur < score < beta:
                score, line = _root_child(board, ctx, move, node_depth, alpha_cur, beta, is_pv=True)
        results.append((score, [move, *line]))
        if count == 1 and score > alpha_cur:
            alpha_cur = score

    results.sort(key=lambda item: item[0], reverse=True)
    return results[:count]


def search(
    board: Board,
    ctx: SearchContext,
    *,
    root_moves: Sequence[int] | None = None,
    depth: int | None = None,
    alpha: float = float("-inf"),
    beta: float = float("inf"),
) -> tuple[float, list[int]]:
    """Full-window root search: best score for the side to move and the principal line."""
    return search_root(
        board,
        ctx,
        root_moves=root_moves,
        depth=depth,
        multipv=1,
        alpha=alpha,
        beta=beta,
    )[0]


def iterative_deepening(
    board: Board,
    ctx: SearchContext,
) -> tuple[float, list[int], list[tuple[int, float, list[int]]]]:
    """Depth 1..max_depth search; returns the final score/PV plus per-depth history."""
    final_score = 0.0
    final_line: list[int] = []
    history: list[tuple[int, float, list[int]]] = []
    trace = ctx.trace if ctx.trace is not None else SearchTrace()
    working = replace(ctx, trace=trace)
    for depth in range(1, max(working.max_depth, 1) + 1):
        before = (
            trace.nodes,
            trace.cutoffs,
            trace.leaf_evals,
            working.tt.stats[1],
            working.tt.stats[2],
        )
        score, line = search(board, working, depth=depth)
        nodes = trace.nodes - before[0]
        cutoffs = trace.cutoffs - before[1]
        leaf_evals = trace.leaf_evals - before[2]
        tt_hits = working.tt.stats[1] - before[3]
        tt_misses = working.tt.stats[2] - before[4]
        trace.add(
            DepthRecord(
                depth=depth,
                score=score,
                nodes=nodes,
                cutoffs=cutoffs,
                tt_hits=tt_hits,
                tt_misses=tt_misses,
                leaf_evals=leaf_evals,
                pv=tuple(line),
            )
        )
        history.append((depth, score, line))
        final_score = score
        final_line = line
    return (final_score, final_line, history)


def _proof_context(ctx: SearchContext) -> SearchContext:
    """Copy ``ctx`` with every heuristic pruning feature disabled for mate proof."""
    return replace(
        ctx,
        pvs=False,
        aspiration=False,
        null_move=False,
        lmr=False,
        lmp=False,
        futility=False,
        razoring=False,
        see_pruning=False,
        check_extension=False,
        singular_extensions=False,
        delta_prune=False,
    )


def iterative_search(
    board: Board,
    ctx: SearchContext,
    *,
    effort: str = "custom",
    max_depth: int | None = None,
) -> SearchResult:
    """Iterative deepening with aspiration, MultiPV, limits and cancellation."""
    trace = ctx.trace if ctx.trace is not None else SearchTrace()
    trace.clear()
    working = replace(ctx, trace=trace)
    if working.mode is SearchMode.PROOF:
        working = _proof_context(working)
    working.tt.new_search()

    depth_limit = (
        max_depth
        if max_depth is not None and max_depth > 0
        else working.limits.effective_depth(working.max_depth)
    )
    depth_limit = max(1, min(depth_limit, 100))
    started = _now_ms()
    if working.deadline is None and working.limits.time_dependent:
        working = replace(
            working,
            deadline=working.limits.deadline(now=started, color=board.side),
            started_ms=started,
        )

    best_score = 0.0
    best_line: list[int] = []
    best_lines: list[tuple[float, list[int]]] = []
    completed_depth = 0
    bound = Bound.EXACT
    previous_score = 0.0
    previous_nodes = 0

    for depth in range(1, depth_limit + 1):
        if _stopped(working, soft=True):
            trace.aborted = True
            break
        before_nodes = trace.nodes
        before_cutoffs = trace.cutoffs
        before_leaves = trace.leaf_evals
        before_hits = working.tt.stats[1]
        before_misses = working.tt.stats[2]
        depth_started = _now_ms()

        try:
            lines: list[tuple[float, list[int]]]
            if (
                working.aspiration
                and depth > 1
                and working.multipv == 1
                and abs(previous_score) < MATE_THRESHOLD
            ):
                delta = max(10.0, working.aspiration_delta)
                alpha = previous_score - delta
                beta = previous_score + delta
                lines = []
                for _attempt in range(4):
                    lines = search_root(
                        board,
                        working,
                        depth=depth,
                        multipv=1,
                        alpha=alpha,
                        beta=beta,
                    )
                    score = lines[0][0]
                    if score <= alpha:
                        bound = Bound.UPPER
                        alpha -= delta
                        delta *= 2.0
                    elif score >= beta:
                        bound = Bound.LOWER
                        beta += delta
                        delta *= 2.0
                    else:
                        bound = Bound.EXACT
                        break
                else:
                    lines = search_root(board, working, depth=depth, multipv=1)
                    bound = Bound.EXACT
            else:
                lines = search_root(board, working, depth=depth, multipv=working.multipv)
                bound = Bound.EXACT
        except SearchStopped:
            trace.aborted = True
            break

        best_lines = lines
        best_score = lines[0][0]
        best_line = list(lines[0][1])
        completed_depth = depth
        nodes = trace.nodes - before_nodes
        hits = working.tt.stats[1] - before_hits
        misses = working.tt.stats[2] - before_misses
        trace.add(
            DepthRecord(
                depth=depth,
                score=best_score,
                nodes=nodes,
                cutoffs=trace.cutoffs - before_cutoffs,
                tt_hits=hits,
                tt_misses=misses,
                leaf_evals=trace.leaf_evals - before_leaves,
                pv=tuple(best_line),
                branching_factor=(nodes / previous_nodes) if previous_nodes else 0.0,
                tt_hit_rate=(hits / (hits + misses)) if hits + misses else 0.0,
                elapsed_ms=_now_ms() - depth_started,
            )
        )
        previous_score = best_score
        previous_nodes = trace.nodes

        if working.limits.mate > 0 and abs(best_score) >= MATE_THRESHOLD:
            plies = int(MATE_SCORE - abs(best_score))
            if plies <= working.limits.mate:
                break
        if _stopped(working):
            trace.aborted = True
            break

    elapsed = max(0.0, _now_ms() - started)
    trace.elapsed_ms = elapsed
    trace.aborted = trace.aborted or _stopped(working)
    nodes = trace.nodes
    nps = (nodes / (elapsed / 1000.0)) if elapsed > 0.0 else 0.0
    lines_out = tuple(
        PVLine(rank=index + 1, score=score, pv=tuple(line))
        for index, (score, line) in enumerate(best_lines)
    )
    return SearchResult(
        score=best_score,
        bound=bound,
        pv=tuple(best_line),
        depth=completed_depth,
        seldepth=trace.seldepth,
        nodes=nodes,
        nps=nps,
        elapsed_ms=elapsed,
        tt_stats=working.tt.stats,
        cutoffs=trace.cutoffs,
        pv_changes=trace.pv_changes,
        effort=effort,
        aborted=trace.aborted,
        lines=lines_out,
    )


def resolve_context(
    *,
    limits: SearchLimits,
    params: ParamRegistry,
    evaluate: Callable[[BoardView], float],
    is_draw: Callable[[BoardView], bool] | None = None,
    max_depth: int | None = None,
    mode: SearchMode | None = None,
    history_keys: Sequence[int] = (),
) -> SearchContext:
    """Build the engine context from the registry and the time limits.

    ``search.max_depth`` is the default depth; ``SearchLimits`` can only lower
    it. The transposition table is sized from ``search.hash_mb`` and every
    pruning switch is copied from the registry so proof work can disable the
    heuristics that would compromise a claim.
    """
    depth_from_limits = max(limits.max_depth, limits.depth)
    if max_depth is not None and max_depth > 0:
        resolved_depth = max_depth
    elif depth_from_limits > 0:
        resolved_depth = depth_from_limits
    else:
        resolved_depth = max(1, int(params["search.max_depth"].default))

    if mode is None:
        mode = SearchMode.TIME_BEST if limits.time_dependent else SearchMode.NODE_DETERMINISTIC

    return SearchContext(
        limits=limits,
        tt=TranspositionTable.from_megabytes(params["search.hash_mb"].default),
        evaluate=evaluate,
        is_draw=is_draw,
        max_depth=resolved_depth,
        delta_prune=bool(params["search.delta_prune"].default),
        qsearch_checks=bool(params["search.qsearch_checks"].default),
        trace=SearchTrace(),
        pvs=bool(params["search.pvs"].default),
        aspiration=bool(params["search.aspiration"].default),
        aspiration_delta=float(params["search.aspiration_delta"].default),
        null_move=bool(params["search.null_move"].default),
        lmr=bool(params["search.lmr"].default),
        lmp=bool(params["search.lmp"].default),
        futility=bool(params["search.futility"].default),
        razoring=bool(params["search.razoring"].default),
        see_pruning=bool(params["search.see_pruning"].default),
        check_extension=bool(params["search.check_extension"].default),
        singular_extensions=bool(params["search.singular_extensions"].default),
        mate_distance=bool(params["search.mate_distance"].default),
        draw_detection=bool(params["search.draw_detection"].default),
        contempt=float(params["search.contempt"].default),
        multipv=max(1, int(params["search.multipv"].default)),
        mode=mode,
        nodes_limit=limits.nodes,
        history_keys=tuple(history_keys),
    )
