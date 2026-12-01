"""UCI protocol parsing and normalisation (Phase 3, step 1).

This module is pure: it turns one protocol line into a typed message and never
touches a process. Engines are allowed to be messy, so unknown fields and
garbage lines are preserved as :class:`Unknown` instead of raising; the adapter
decides what matters. Encoding tolerance lives in the client, which decodes
bytes with ``errors="replace"`` before calling :func:`parse_line`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from chess_observatory.core.fen import STARTING_FEN
from chess_observatory.search.engine import MATE_SCORE
from chess_observatory.search.limits import SearchLimits


class ScoreBound(StrEnum):
    """Optional UCI score qualifier."""

    EXACT = "exact"
    LOWER = "lowerbound"
    UPPER = "upperbound"


@dataclass(frozen=True, slots=True)
class Score:
    """An engine score, either centipawns or a mate distance in moves."""

    cp: int | None = None
    mate: int | None = None
    bound: ScoreBound = ScoreBound.EXACT

    @property
    def is_mate(self) -> bool:
        """Whether this score is a forced mate."""
        return self.mate is not None

    def centipawns(self, *, mate_score: float = MATE_SCORE) -> float:
        """Convert to the project's centipawn scale, preserving the sign."""
        if self.mate is not None:
            sign = 1.0 if self.mate >= 0 else -1.0
            return sign * (mate_score - abs(self.mate))
        return float(self.cp or 0)


@dataclass(frozen=True, slots=True)
class Info:
    """One normalised ``info`` line; absent fields stay ``None``."""

    raw: str
    depth: int | None = None
    seldepth: int | None = None
    multipv: int = 1
    score: Score | None = None
    nodes: int | None = None
    nps: int | None = None
    hashfull: int | None = None
    time_ms: int | None = None
    pv: tuple[str, ...] = ()
    wdl: tuple[int, int, int] | None = None
    curr_move: str | None = None
    string: str | None = None


@dataclass(frozen=True, slots=True)
class BestMove:
    """A ``bestmove`` line; ``move`` is ``"0000"`` when the engine has none."""

    raw: str
    move: str
    ponder: str | None = None


@dataclass(frozen=True, slots=True)
class EngineId:
    """One ``id`` line: engines send name and author separately."""

    raw: str
    name: str | None = None
    author: str | None = None


@dataclass(frozen=True, slots=True)
class OptionSpec:
    """One advertised engine option."""

    raw: str
    name: str
    type: str
    default: str | None = None
    min_value: int | None = None
    max_value: int | None = None
    values: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class UciOk:
    """The ``uciok`` handshake terminator."""

    raw: str


@dataclass(frozen=True, slots=True)
class ReadyOk:
    """The ``readyok`` synchronisation terminator."""

    raw: str


@dataclass(frozen=True, slots=True)
class Unknown:
    """A line the parser does not understand, kept for diagnostics."""

    raw: str


Message = Info | BestMove | EngineId | OptionSpec | UciOk | ReadyOk | Unknown

_OPTION_RE = re.compile(r"^option name (?P<name>.+?) type (?P<type>\S+)(?P<rest>.*)$")
_DEFAULT_RE = re.compile(r"(?:^|\s)default\s+(.*?)(?=\s+(?:min|max|var)\s+|$)")
_MIN_RE = re.compile(r"(?:^|\s)min\s+(-?\d+)")
_MAX_RE = re.compile(r"(?:^|\s)max\s+(-?\d+)")
_VAR_RE = re.compile(r"(?:^|\s)var\s+(\S+)")


def parse_line(line: str) -> Message | None:
    """Parse one UCI line; blank lines return ``None``."""
    text = line.strip()
    if not text:
        return None
    head, _, rest = text.partition(" ")
    if head == "uciok":
        return UciOk(raw=text)
    if head == "readyok":
        return ReadyOk(raw=text)
    if head == "bestmove":
        return _parse_bestmove(text, rest)
    if head == "info":
        return _parse_info(text, rest)
    if head == "id":
        return _parse_id(text, rest)
    if head == "option":
        return _parse_option(text)
    return Unknown(raw=text)


def _parse_bestmove(raw: str, rest: str) -> BestMove:
    tokens = rest.split()
    move = tokens[0] if tokens else "0000"
    ponder: str | None = None
    if len(tokens) >= 3 and tokens[1] == "ponder":
        ponder = tokens[2]
    return BestMove(raw=raw, move=move, ponder=ponder)


def _parse_id(raw: str, rest: str) -> EngineId:
    kind, _, remainder = rest.partition(" ")
    text = remainder.strip() or None
    if kind == "name":
        return EngineId(raw=raw, name=text)
    if kind == "author":
        return EngineId(raw=raw, author=text)
    return EngineId(raw=raw)


def _parse_option(raw: str) -> OptionSpec | Unknown:
    match = _OPTION_RE.match(raw)
    if match is None:
        return Unknown(raw=raw)
    rest = match.group("rest")
    default_match = _DEFAULT_RE.search(rest)
    min_match = _MIN_RE.search(rest)
    max_match = _MAX_RE.search(rest)
    return OptionSpec(
        raw=raw,
        name=match.group("name").strip(),
        type=match.group("type"),
        default=default_match.group(1).strip() if default_match else None,
        min_value=int(min_match.group(1)) if min_match else None,
        max_value=int(max_match.group(1)) if max_match else None,
        values=tuple(_VAR_RE.findall(rest)),
    )


def _parse_info(raw: str, rest: str) -> Info:
    tokens = rest.split()
    depth: int | None = None
    seldepth: int | None = None
    multipv = 1
    score: Score | None = None
    nodes: int | None = None
    nps: int | None = None
    hashfull: int | None = None
    time_ms: int | None = None
    pv: tuple[str, ...] = ()
    wdl: tuple[int, int, int] | None = None
    curr_move: str | None = None
    string: str | None = None

    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "pv":
            pv = tuple(tokens[index + 1 :])
            break
        if token == "string":
            string = " ".join(tokens[index + 1 :])
            break
        if token == "score" and index + 2 < len(tokens):
            unit = tokens[index + 1]
            try:
                amount = int(tokens[index + 2])
            except ValueError:
                index += 1
                continue
            bound = ScoreBound.EXACT
            if index + 3 < len(tokens):
                qualifier = tokens[index + 3]
                if qualifier in {"lowerbound", "upperbound"}:
                    bound = ScoreBound(qualifier)
                    index += 1
            score = (
                Score(cp=amount, bound=bound)
                if unit == "cp"
                else Score(mate=amount, bound=bound)
                if unit == "mate"
                else None
            )
            index += 3
            continue
        if token == "wdl" and index + 3 < len(tokens):
            try:
                wdl = (int(tokens[index + 1]), int(tokens[index + 2]), int(tokens[index + 3]))
            except ValueError:
                wdl = None
            index += 4
            continue
        if token == "currmove" and index + 1 < len(tokens):
            curr_move = tokens[index + 1]
            index += 2
            continue
        value = _int_at(tokens, index + 1)
        if token == "depth":
            depth = value
        elif token == "seldepth":
            seldepth = value
        elif token == "multipv":
            multipv = value or 1
        elif token == "nodes":
            nodes = value
        elif token == "nps":
            nps = value
        elif token == "hashfull":
            hashfull = value
        elif token == "time":
            time_ms = value
        index += 1

    return Info(
        raw=raw,
        depth=depth,
        seldepth=seldepth,
        multipv=multipv,
        score=score,
        nodes=nodes,
        nps=nps,
        hashfull=hashfull,
        time_ms=time_ms,
        pv=pv,
        wdl=wdl,
        curr_move=curr_move,
        string=string,
    )


def _int_at(tokens: Sequence[str], index: int) -> int | None:
    if index >= len(tokens):
        return None
    try:
        return int(tokens[index])
    except ValueError:
        return None


def format_position(fen: str | None, moves: Sequence[str] = ()) -> str:
    """Build a ``position`` command; ``None`` or the start FEN means ``startpos``."""
    if fen is None or fen == STARTING_FEN:
        command = "position startpos"
    else:
        command = f"position fen {fen.strip()}"
    if moves:
        command += " moves " + " ".join(moves)
    return command


def format_go(limits: SearchLimits, *, ponder: bool = False) -> str:
    """Build a ``go`` command from the shared search limits."""
    tokens: list[str] = ["go"]
    if limits.infinite:
        tokens.append("infinite")
    if limits.movetime_ms > 0.0:
        tokens += ["movetime", _number(limits.movetime_ms)]
    if limits.depth > 0:
        tokens += ["depth", str(limits.depth)]
    if limits.nodes > 0:
        tokens += ["nodes", str(limits.nodes)]
    if limits.mate > 0:
        tokens += ["mate", str(limits.mate)]
    if limits.wtime_ms > 0.0:
        tokens += ["wtime", _number(limits.wtime_ms)]
    if limits.btime_ms > 0.0:
        tokens += ["btime", _number(limits.btime_ms)]
    if limits.winc_ms > 0.0:
        tokens += ["winc", _number(limits.winc_ms)]
    if limits.binc_ms > 0.0:
        tokens += ["binc", _number(limits.binc_ms)]
    if ponder:
        tokens.append("ponder")
    if len(tokens) == 1:
        tokens.append("infinite")
    return " ".join(tokens)


def _number(value: float) -> str:
    number = int(value)
    return str(number) if float(number) == value else str(value)
