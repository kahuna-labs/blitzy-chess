"""Blitzy chess tactical acceptance cases, adapted to Big Kahuna.

Source cases and limits:
https://github.com/Blitzy-Sandbox/blitzy-chess/blob/main/backend/tests/test_search.py

Place in BK's tests/ directory and run from the project root:
    python -m pytest tests/test_blitzy_tactical_bk.py -v

No changes to BK's engine are required. The search-only path excludes book
and tablebase moves, as the original Blitzy tactical suite does.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

import chess
import pytest

from backend.engine.search import AIChessSearchEngine, _MATE_THRESHOLD
from backend.models import AiSearchLimits


@dataclass(frozen=True)
class SearchResult:
    best_move: chess.Move
    score_cp: int
    depth: int
    time_s: float


def best(fen: str, depth: int = 6, time_s: float = 10.0) -> SearchResult:
    """Use a fresh BK searcher and expose its actual root search score.

    BK's public iterative_deepening() discards the root scores and depth.
    Calling the same underlying method retains them without changing search
    behavior or substituting a static evaluation for a minimax score.
    """
    engine = AIChessSearchEngine()
    position = chess.Board(fen)
    started = monotonic()
    move, root_scores, completed_depth = engine._iterative_deepening_result(
        position, AiSearchLimits(depth=depth, time_budget_seconds=time_s)
    )
    return SearchResult(move, dict(root_scores)[move], completed_depth,
                        monotonic() - started)


@pytest.mark.parametrize(
    ("fen", "uci"),
    [
        ("6k1/5ppp/8/8/8/8/5PPP/R5K1 w - - 0 1", "a1a8"),
        ("k7/7R/1K6/8/8/8/8/8 w - - 0 1", "h7h8"),
        ("6k1/5ppp/8/8/8/8/8/4R1K1 w - - 0 1", "e1e8"),
    ],
    ids=["mate1_ra8", "mate1_rh8", "mate1_re8"],
)
def test_finds_mate_in_one(fen, uci):
    result = best(fen, depth=3)
    assert result.best_move == chess.Move.from_uci(uci)
    board = chess.Board(fen)
    board.push(result.best_move)
    assert board.is_checkmate()
    assert result.score_cp >= _MATE_THRESHOLD


@pytest.mark.parametrize(
    "fen",
    [
        "8/8/8/8/3Q4/k7/8/1K6 w - - 0 1",
        "8/8/8/8/2R5/k7/8/1K6 w - - 0 1",
    ],
    ids=["mate2_kqk", "mate2_krk"],
)
def test_finds_mate_in_two(fen):
    result = best(fen, depth=6)
    assert result.best_move in chess.Board(fen).legal_moves
    assert result.score_cp >= _MATE_THRESHOLD


@pytest.mark.parametrize(
    ("fen", "uci", "min_cp"),
    [
        ("rnb1kbnr/pppp1ppp/8/4p3/7q/5N2/PPPPPPPP/RNBQKB1R w KQkq - 0 1", "f3h4", 200),
        ("4k3/8/8/3r4/8/8/3Q4/4K3 w - - 0 1", "d2d5", 200),
    ],
    ids=["hang_queen_h4", "hang_rook_d5"],
)
def test_wins_hanging_piece(fen, uci, min_cp):
    result = best(fen, depth=5)
    assert result.best_move == chess.Move.from_uci(uci)
    assert result.score_cp > min_cp


def test_passed_pawn_promotes():
    result = best("8/2P5/8/8/8/7k/8/K7 w - - 0 1", depth=5)
    assert result.best_move.from_square == chess.C7
    assert result.best_move.promotion == chess.QUEEN
    assert result.score_cp > 200


def test_passed_pawn_pushes():
    result = best("8/8/1P6/8/8/8/7k/K7 w - - 0 1", depth=6)
    assert result.best_move.from_square == chess.B6
    assert result.score_cp > 150


def test_avoids_stalemate():
    fen = "k7/6Q1/4K3/8/8/8/8/8 w - - 0 1"
    result = best(fen, depth=6)
    board = chess.Board(fen)
    board.push(result.best_move)
    assert not board.is_stalemate()
    assert result.best_move != chess.Move.from_uci("g7c7")
    assert result.score_cp > 300


# Four additional engine-contract cases from Blitzy's suite. These are
# distinguished from the ten tactical cases above for comparative scoring.

def test_search_returns_legal_move():
    result = best(chess.STARTING_FEN, depth=4)
    assert result.best_move in chess.Board().legal_moves
    assert isinstance(result.score_cp, int)
    assert result.depth >= 1
    assert result.time_s >= 0.0
    # BK does not expose a node count in its search return value.


@pytest.mark.skip(reason="BK does not return a principal variation; no equivalent observable contract")
def test_search_pv_starts_with_best_move():
    pass


def test_search_from_tier_easy():
    config = Path(__file__).resolve().parents[1] / "shared" / "config.json"
    easy = json.loads(config.read_text(encoding="utf-8"))["AI_TIERS"]["easy"]
    limits = AiSearchLimits(**easy)
    assert limits.depth == 4
    board = chess.Board()
    move = AIChessSearchEngine().iterative_deepening(board, limits)
    assert chess.Move.from_uci(move.uci) in board.legal_moves


def test_search_handles_terminal_position():
    board = chess.Board("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 0 1")
    assert board.is_checkmate()
    # Blitzy returns None for a terminal position. BK explicitly rejects it
    # with ValueError. Both prevent a move; their Python contracts differ.
    with pytest.raises(ValueError, match="Search requires a position with a legal move"):
        AIChessSearchEngine().iterative_deepening(
            board, AiSearchLimits(depth=4, time_budget_seconds=10.0)
        )
