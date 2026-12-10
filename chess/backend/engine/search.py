from __future__ import annotations

import chess
import chess.polyglot
import chess.syzygy
from collections import OrderedDict
from contextvars import ContextVar
from dataclasses import dataclass
from math import floor, log
from random import choices
from sys import getsizeof
from threading import RLock
from time import monotonic
from typing import Callable, TypeVar

from backend.contracts.concurrency import SearchCacheCoordinator
from backend.models import (
    AiMoveAnalysis,
    AiSearchCandidateResult,
    AiSearchLimits,
    ChessMove,
    EvaluationComponentsCp,
    PromotionPiece,
    ScoredMoveAlternative,
)


__all__ = ["AIChessSearchEngine", "InitializedChessSearchResources"]


_SCORE_INFINITY = 32_000
_MATE_SCORE = 30_000
_MATE_THRESHOLD = _MATE_SCORE - 1_000
_MAX_TRANSPOSITION_ENTRIES = 1 << 20
_MAX_TRANSPOSITION_BYTES = 256 * 1024 * 1024

_PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}

_PROMOTION_FROM_CHESS = {
    chess.QUEEN: PromotionPiece.QUEEN,
    chess.ROOK: PromotionPiece.ROOK,
    chess.BISHOP: PromotionPiece.BISHOP,
    chess.KNIGHT: PromotionPiece.KNIGHT,
}


class _SearchDeadlineExpired(Exception):
    pass


@dataclass(frozen=True, slots=True)
class _TranspositionEntry:
    depth: int
    score: int
    bound: int
    best_move: chess.Move | None


@dataclass(frozen=True, slots=True)
class InitializedChessSearchResources:
    """Startup-opened readers supplied to the synchronous search engine."""

    opening_book_reader: chess.polyglot.MemoryMappedReader
    syzygy_tablebases: tuple[chess.syzygy.Tablebase, ...]


@dataclass(slots=True)
class _SearchState:
    deadline: float
    nodes: int = 0


_T = TypeVar("_T")


class AIChessSearchEngine:
    """Framework-independent synchronous chess search and analysis service."""

    def __init__(
        self,
        search_cache_coordinator: SearchCacheCoordinator | None = None,
    ) -> None:
        self._search_cache_coordinator = search_cache_coordinator
        self._cache_lock = RLock()
        self._transposition_table: OrderedDict[int, _TranspositionEntry] = (
            OrderedDict()
        )
        self._transposition_entry_bytes = 0
        self._pawn_structure_cache: dict[int, int] = {}
        self._killer_moves: dict[int, tuple[chess.Move, ...]] = {}
        self._history_scores: dict[
            tuple[chess.Color, int, int, int | None], int
        ] = {}
        self._search_state: ContextVar[_SearchState | None] = ContextVar(
            f"ai_chess_search_state_{id(self)}",
            default=None,
        )
        self._initialized_resources: ContextVar[
            InitializedChessSearchResources | None
        ] = ContextVar(
            f"ai_chess_search_resources_{id(self)}",
            default=None,
        )

    def initialize_transposition_table(self) -> None:
        """Initialize the shared table in place and enforce its startup bounds."""

        def operation() -> None:
            self._transposition_entry_bytes = sum(
                self._entry_size(key, entry)
                for key, entry in self._transposition_table.items()
            )
            while (
                len(self._transposition_table) > _MAX_TRANSPOSITION_ENTRIES
                or self._transposition_table_bytes() > _MAX_TRANSPOSITION_BYTES
            ):
                key, entry = self._transposition_table.popitem(last=False)
                self._transposition_entry_bytes -= self._entry_size(key, entry)

        self._run_cache_operation(operation)

    def search(
        self,
        position: chess.Board,
        limits: AiSearchLimits,
        initialized_resources: InitializedChessSearchResources,
    ) -> AiSearchCandidateResult:
        """"""

        def operation() -> AiSearchCandidateResult:
            resource_token = self._initialized_resources.set(
                initialized_resources
            )
            try:
                book_move = self.probe_opening_book(position)
                if book_move is not None:
                    return self._result_for_direct_move(
                        position,
                        book_move,
                        "Selected the move supplied by the Polyglot opening book.",
                    )

                tablebase_move = self.probe_syzygy(position)
                if tablebase_move is not None:
                    return self._result_for_direct_move(
                        position,
                        tablebase_move,
                        "Selected a move supplied by the Syzygy tablebase.",
                    )

                move, root_scores, completed_depth = (
                    self._iterative_deepening_result(position, limits)
                )
                evaluation = self._evaluate_components(position)
                alternatives = tuple(
                    ScoredMoveAlternative(
                        move=self._to_domain_move(alternative),
                        score_cp=score,
                    )
                    for alternative, score in sorted(
                        (
                            (candidate, score)
                            for candidate, score in root_scores
                            if candidate != move
                        ),
                        key=lambda item: (-item[1], item[0].uci()),
                    )[:3]
                )
                score = next(
                    (
                        candidate_score
                        for candidate, candidate_score in root_scores
                        if candidate == move
                    ),
                    self._root_static_score(position, move),
                )
                analysis = AiMoveAnalysis(
                    why=(
                        f"Selected {move.uci()} after a completed search "
                        f"through depth {completed_depth}, with a score of "
                        f"{score:+d} centipawns from the moving side's "
                        "perspective."
                    ),
                    evaluation=evaluation,
                    alternatives=alternatives,
                )
                return AiSearchCandidateResult(
                    move=self._to_domain_move(move),
                    analysis=analysis,
                )
            finally:
                self._initialized_resources.reset(resource_token)

        #  Startup table initialization and handoff remain owned
        # by AISearchRuntimeDependenciesDataAccessManager.
        return operation()

    def probe_opening_book(
        self,
        position: chess.Board,
    ) -> ChessMove | None:
        """Probe the startup-loaded Polyglot reader before ordinary search."""
        resources = self._initialized_resources.get()
        if resources is None:
            raise RuntimeError("Initialized chess search resources are required.")

        legal_entries = tuple(
            entry
            for entry in resources.opening_book_reader.find_all(
                position,
                minimum_weight=1,
            )
            if position.is_legal(entry.move)
        )
        if not legal_entries:
            return None
        entry = choices(
            legal_entries,
            weights=tuple(candidate.weight for candidate in legal_entries),
            k=1,
        )[0]
        return self._to_domain_move(entry.move)

    def probe_syzygy(
        self,
        position: chess.Board,
    ) -> ChessMove | None:
        """Probe initialized Syzygy readers when their resource contract exists."""
        resources = self._initialized_resources.get()
        if resources is None:
            raise RuntimeError("Initialized chess search resources are required.")
        if not resources.syzygy_tablebases:
            return None

        best_move: chess.Move | None = None
        best_score = -3
        for move in tuple(position.legal_moves):
            position.push(move)
            try:
                child_score: int | None = None
                for tablebase in resources.syzygy_tablebases:
                    try:
                        child_score = tablebase.probe_wdl(position)
                    except chess.syzygy.MissingTableError:
                        continue
                    break
                if child_score is None:
                    return None
            finally:
                position.pop()

            score = -child_score
            if (
                score > best_score
                or (
                    score == best_score
                    and best_move is not None
                    and move.uci() < best_move.uci()
                )
            ):
                best_move = move
                best_score = score

        return self._to_domain_move(best_move) if best_move is not None else None

    def iterative_deepening(
        self,
        position: chess.Board,
        limits: AiSearchLimits,
    ) -> ChessMove:
        """Search to the configured depth, retaining only completed iterations."""

        def operation() -> ChessMove:
            move, _, _ = self._iterative_deepening_result(position, limits)
            return self._to_domain_move(move)

        return operation()

    def negamax(
        self,
        position: chess.Board,
        depth: int,
        alpha: int,
        beta: int,
    ) -> int:
        """Evaluate a position using negamax, alpha-beta, and PVS."""

        def operation() -> int:
            return self._with_search_state(
                float("inf"),
                lambda: self._negamax(
                    position,
                    depth,
                    alpha,
                    beta,
                    ply=0,
                    check_extensions=0,
                ),
            )

        return operation()

    def quiescence(
        self,
        position: chess.Board,
        alpha: int,
        beta: int,
    ) -> int:
        """Search tactical continuations using SEE and delta pruning."""

        def operation() -> int:
            return self._with_search_state(
                float("inf"),
                lambda: self._quiescence(position, alpha, beta, ply=0),
            )

        return operation()

    def evaluate(self, position: chess.Board) -> EvaluationComponentsCp:
        """Return a white-perspective centipawn evaluation."""

        return self._evaluate_components(position)

    def transposition_key(self, position: chess.Board) -> int:
        """Return the public Polyglot Zobrist key for the full position."""
        return chess.polyglot.zobrist_hash(position)

    def _run_cache_operation(self, operation: Callable[[], _T]) -> _T:
        coordinator = self._search_cache_coordinator
        if coordinator is None:
            with self._cache_lock:
                return operation()
        return coordinator.run_cache_operation(operation)

    def _with_search_state(
        self,
        deadline: float,
        operation: Callable[[], _T],
    ) -> _T:
        if self._search_state.get() is not None:
            return operation()

        token = self._search_state.set(_SearchState(deadline=deadline))
        try:
            return operation()
        finally:
            self._search_state.reset(token)

    def _check_deadline(self) -> None:
        state = self._search_state.get()
        if state is not None:
            state.nodes += 1
            if state.nodes & 255 == 0 and monotonic() >= state.deadline:
                raise _SearchDeadlineExpired

    def _iterative_deepening_result(
        self,
        position: chess.Board,
        limits: AiSearchLimits,
    ) -> tuple[chess.Move, list[tuple[chess.Move, int]], int]:
        root_moves = list(position.legal_moves)
        if not root_moves:
            raise ValueError("Search requires a position with a legal move.")

        fallback_move = root_moves[0]
        best_move = fallback_move
        completed_scores: list[tuple[chess.Move, int]] = []
        completed_depth = 0
        previous_score: int | None = None
        deadline = monotonic() + limits.time_budget_seconds

        def search_iterations() -> tuple[
            chess.Move,
            list[tuple[chess.Move, int]],
            int,
        ]:
            nonlocal best_move
            nonlocal completed_scores
            nonlocal completed_depth
            nonlocal previous_score

            for depth in range(1, limits.depth + 1):
                if previous_score is None:
                    alpha, beta = -_SCORE_INFINITY, _SCORE_INFINITY
                    window = _SCORE_INFINITY
                else:
                    window = 25
                    alpha = max(-_SCORE_INFINITY, previous_score - window)
                    beta = min(_SCORE_INFINITY, previous_score + window)

                try:
                    while True:
                        iteration_scores = self._search_root(
                            position,
                            root_moves,
                            depth,
                            alpha,
                            beta,
                        )
                        iteration_best = max(
                            iteration_scores,
                            key=lambda item: (item[1], _reverse_uci(item[0])),
                        )
                        iteration_score = iteration_best[1]

                        if iteration_score <= alpha and alpha > -_SCORE_INFINITY:
                            if previous_score is None:
                                break
                            window = min(_SCORE_INFINITY, window * 2)
                            alpha = max(
                                -_SCORE_INFINITY,
                                previous_score - window,
                            )
                            beta = min(
                                _SCORE_INFINITY,
                                previous_score + window,
                            )
                            continue

                        if iteration_score >= beta and beta < _SCORE_INFINITY:
                            if previous_score is None:
                                break
                            window = min(_SCORE_INFINITY, window * 2)
                            alpha = max(
                                -_SCORE_INFINITY,
                                previous_score - window,
                            )
                            beta = min(
                                _SCORE_INFINITY,
                                previous_score + window,
                            )
                            continue

                        break
                except _SearchDeadlineExpired:
                    break

                completed_scores = iteration_scores
                best_move = iteration_best[0]
                previous_score = iteration_score
                completed_depth = depth

            return best_move, completed_scores, completed_depth

        result = self._with_search_state(deadline, search_iterations)
        if result[1]:
            return result

        fallback_score = self._root_static_score(position, fallback_move)
        return fallback_move, [(fallback_move, fallback_score)], 0

    def _search_root(
        self,
        position: chess.Board,
        root_moves: list[chess.Move],
        depth: int,
        alpha: int,
        beta: int,
    ) -> list[tuple[chess.Move, int]]:
        self._check_deadline()
        tt_entry = self._get_transposition_entry(
            self.transposition_key(position)
        )
        ordered_moves = sorted(
            root_moves,
            key=lambda move: self._move_order_score(
                position,
                move,
                ply=0,
                tt_move=tt_entry.best_move if tt_entry is not None else None,
            ),
            reverse=True,
        )

        scores: list[tuple[chess.Move, int]] = []
        current_alpha = alpha
        for index, move in enumerate(ordered_moves):
            self._check_deadline()
            position.push(move)
            try:
                if index == 0:
                    score = -self._negamax(
                        position,
                        depth - 1,
                        -beta,
                        -current_alpha,
                        ply=1,
                        check_extensions=0,
                    )
                else:
                    score = -self._negamax(
                        position,
                        depth - 1,
                        -current_alpha - 1,
                        -current_alpha,
                        ply=1,
                        check_extensions=0,
                    )
                    if current_alpha < score < beta:
                        score = -self._negamax(
                            position,
                            depth - 1,
                            -beta,
                            -current_alpha,
                            ply=1,
                            check_extensions=0,
                        )
            finally:
                position.pop()

            scores.append((move, score))
            current_alpha = max(current_alpha, score)
            if current_alpha >= beta:
                break

        return scores

    def _negamax(
        self,
        position: chess.Board,
        depth: int,
        alpha: int,
        beta: int,
        ply: int,
        check_extensions: int,
        excluded_move: chess.Move | None = None,
        allow_null_move: bool = True,
    ) -> int:
        self._check_deadline()

        terminal_score = self._terminal_score(position, ply)
        if terminal_score is not None:
            return terminal_score

        in_check = position.is_check()
        if in_check and check_extensions < 2:
            depth += 1
            check_extensions += 1

        if depth <= 0:
            return self._quiescence(position, alpha, beta, ply)

        original_alpha = alpha
        key = self.transposition_key(position)
        entry = self._get_transposition_entry(key)
        tt_move = entry.best_move if entry is not None else None

        if entry is not None and excluded_move is None and entry.depth >= depth:
            tt_score = self._score_from_table(entry.score, ply)
            if entry.bound == 0:
                return tt_score
            if entry.bound == 1 and tt_score >= beta:
                return tt_score
            if entry.bound == 2 and tt_score <= alpha:
                return tt_score

        if (
            allow_null_move
            and excluded_move is None
            and not in_check
            and depth >= 3
            and beta < _MATE_THRESHOLD
            and any(
                piece.piece_type not in (chess.PAWN, chess.KING)
                for piece in position.piece_map().values()
                if piece.color == position.turn
            )
        ):
            reduction = 3 + depth // 6
            position.push(chess.Move.null())
            try:
                null_score = -self._negamax(
                    position,
                    max(0, depth - 1 - reduction),
                    -beta,
                    -beta + 1,
                    ply + 1,
                    check_extensions,
                    allow_null_move=False,
                )
            finally:
                position.pop()
            if null_score >= beta:
                return null_score

        static_score = self._score_for_side(position)
        futility_margin = {1: 200, 2: 350, 3: 500}.get(depth)
        legal_moves = list(position.legal_moves)
        singular_move = (
            entry.best_move
            if (
                entry is not None
                and entry.depth >= depth - 2
                and entry.bound in (0, 1)
                and len(legal_moves) > 1
                and depth >= 6
                and excluded_move is None
            )
            else None
        )
        singular_threshold = (
            self._score_from_table(entry.score, ply) - 50
            if singular_move is not None and entry is not None
            else None
        )

        ordered_moves = sorted(
            legal_moves,
            key=lambda move: self._move_order_score(
                position,
                move,
                ply,
                tt_move,
            ),
            reverse=True,
        )

        best_score = -_SCORE_INFINITY
        best_move: chess.Move | None = None
        searched_moves = 0

        for move_index, move in enumerate(ordered_moves, start=1):
            if move == excluded_move:
                continue

            if (
                futility_margin is not None
                and not in_check
                and searched_moves > 0
                and not position.is_capture(move)
                and move.promotion is None
                and static_score + futility_margin <= alpha
            ):
                continue

            extension = 0
            if move == singular_move and singular_threshold is not None:
                alternative_score = self._negamax(
                    position,
                    max(1, depth // 2),
                    singular_threshold - 1,
                    singular_threshold,
                    ply,
                    check_extensions,
                    excluded_move=move,
                    allow_null_move=False,
                )
                if alternative_score < singular_threshold:
                    extension = 1

            child_depth = depth - 1 + extension
            quiet_move = (
                not position.is_capture(move) and move.promotion is None
            )
            reduction = 0
            if (
                searched_moves >= 3
                and depth >= 3
                and quiet_move
                and not in_check
            ):
                reduction = max(
                    1,
                    floor(log(depth) * log(move_index) / 2.0),
                )

            position.push(move)
            try:
                if searched_moves == 0:
                    score = -self._negamax(
                        position,
                        child_depth,
                        -beta,
                        -alpha,
                        ply + 1,
                        check_extensions,
                    )
                else:
                    score = -self._negamax(
                        position,
                        max(0, child_depth - reduction),
                        -alpha - 1,
                        -alpha,
                        ply + 1,
                        check_extensions,
                    )
                    if reduction and score > alpha:
                        score = -self._negamax(
                            position,
                            child_depth,
                            -alpha - 1,
                            -alpha,
                            ply + 1,
                            check_extensions,
                        )
                    if alpha < score < beta:
                        score = -self._negamax(
                            position,
                            child_depth,
                            -beta,
                            -alpha,
                            ply + 1,
                            check_extensions,
                        )
            finally:
                position.pop()

            searched_moves += 1
            if score > best_score:
                best_score = score
                best_move = move
            if score > alpha:
                alpha = score

            if alpha >= beta:
                if quiet_move:
                    self._record_killer(ply, move)
                    history_key = (
                        position.turn,
                        move.from_square,
                        move.to_square,
                        move.promotion,
                    )
                    self._increase_history_score(history_key, depth * depth)
                break

        if searched_moves == 0:
            if excluded_move is not None:
                return alpha
            return self._terminal_score(position, ply) or 0

        # A singular-extension verification search excludes one legal move,
        # so its score is not a valid transposition result for this position.
        if best_move is not None and excluded_move is None:
            if best_score <= original_alpha:
                bound = 2
            elif best_score >= beta:
                bound = 1
            else:
                bound = 0
            self._store_transposition_entry(
                key,
                _TranspositionEntry(
                    depth=depth,
                    score=self._score_to_table(best_score, ply),
                    bound=bound,
                    best_move=best_move,
                ),
            )

        return best_score

    def _quiescence(
        self,
        position: chess.Board,
        alpha: int,
        beta: int,
        ply: int,
    ) -> int:
        self._check_deadline()
        terminal_score = self._terminal_score(position, ply)
        if terminal_score is not None:
            return terminal_score

        in_check = position.is_check()
        stand_pat = self._score_for_side(position)
        if not in_check:
            if stand_pat >= beta:
                return stand_pat
            alpha = max(alpha, stand_pat)

        tactical_moves = [
            move
            for move in position.legal_moves
            if in_check
            or position.is_capture(move)
            or move.promotion is not None
        ]
        tactical_moves.sort(
            key=lambda move: self._move_order_score(
                position,
                move,
                ply,
                None,
            ),
            reverse=True,
        )

        best_score = -_SCORE_INFINITY if in_check else stand_pat
        for move in tactical_moves:
            if (
                not in_check
                and position.is_capture(move)
                and move.promotion is None
            ):
                captured_value = self._captured_piece_value(position, move)
                if stand_pat + captured_value + 200 < alpha:
                    continue
                if self._static_exchange_evaluation(position, move) < 0:
                    continue

            position.push(move)
            try:
                score = -self._quiescence(
                    position,
                    -beta,
                    -alpha,
                    ply + 1,
                )
            finally:
                position.pop()

            best_score = max(best_score, score)
            alpha = max(alpha, score)
            if alpha >= beta:
                break

        if in_check and not tactical_moves:
            return -_MATE_SCORE + ply
        return best_score

    def _evaluate_components(
        self,
        position: chess.Board,
    ) -> EvaluationComponentsCp:
        material_cp = 0
        piece_square_cp = 0
        phase = 0

        phase_weights = {
            chess.KNIGHT: 1,
            chess.BISHOP: 1,
            chess.ROOK: 2,
            chess.QUEEN: 4,
        }

        for square, piece in position.piece_map().items():
            sign = 1 if piece.color == chess.WHITE else -1
            material_cp += sign * _PIECE_VALUES[piece.piece_type]
            phase += phase_weights.get(piece.piece_type, 0)
            middle_game, end_game = self._piece_square_values(
                piece.piece_type,
                square,
                piece.color,
            )
            piece_square_cp += sign * (
                middle_game * min(24, phase) + end_game * (24 - min(24, phase))
            ) // 24

        bounded_phase = min(24, phase)
        piece_square_cp = 0
        for square, piece in position.piece_map().items():
            sign = 1 if piece.color == chess.WHITE else -1
            middle_game, end_game = self._piece_square_values(
                piece.piece_type,
                square,
                piece.color,
            )
            piece_square_cp += sign * (
                middle_game * bounded_phase
                + end_game * (24 - bounded_phase)
            ) // 24

        pawn_structure_cp = self._pawn_structure_evaluation(position)
        king_safety_cp = self._king_safety_evaluation(position)
        mobility_cp = self._mobility_evaluation(position)
        total_cp = (
            material_cp
            + piece_square_cp
            + pawn_structure_cp
            + king_safety_cp
            + mobility_cp
        )
        return EvaluationComponentsCp(
            material_cp=material_cp,
            piece_square_cp=piece_square_cp,
            pawn_structure_cp=pawn_structure_cp,
            king_safety_cp=king_safety_cp,
            mobility_cp=mobility_cp,
            total_cp=total_cp,
        )

    def _piece_square_values(
        self,
        piece_type: chess.PieceType,
        square: chess.Square,
        color: chess.Color,
    ) -> tuple[int, int]:
        file_index = chess.square_file(square)
        rank_index = chess.square_rank(square)
        relative_rank = rank_index if color == chess.WHITE else 7 - rank_index
        center_distance = (
            abs(file_index - 3.5) + abs(rank_index - 3.5)
        )

        if piece_type == chess.PAWN:
            return (
                relative_rank * 7 - round(abs(file_index - 3.5) * 2),
                relative_rank * 12 - round(abs(file_index - 3.5)),
            )
        if piece_type == chess.KNIGHT:
            centrality = round((7 - center_distance) * 8)
            return centrality, centrality
        if piece_type == chess.BISHOP:
            centrality = round((7 - center_distance) * 5)
            return centrality, centrality
        if piece_type == chess.ROOK:
            return relative_rank * 2, round((7 - center_distance) * 2)
        if piece_type == chess.QUEEN:
            centrality = round((7 - center_distance) * 2)
            return centrality, centrality
        if piece_type == chess.KING:
            return (
                -round((7 - center_distance) * 6),
                round((7 - center_distance) * 8),
            )
        return 0, 0

    def _pawn_structure_evaluation(self, position: chess.Board) -> int:
        key = self._pawn_structure_key(position)
        cached = self._get_pawn_structure_score(key)
        if cached is not None:
            return cached

        score = 0
        for color in (chess.WHITE, chess.BLACK):
            sign = 1 if color == chess.WHITE else -1
            pawns = position.pieces(chess.PAWN, color)
            enemy_pawns = position.pieces(chess.PAWN, not color)
            file_counts = [
                sum(
                    chess.square_file(square) == file_index
                    for square in pawns
                )
                for file_index in range(8)
            ]

            for file_index, count in enumerate(file_counts):
                if count > 1:
                    score -= sign * 12 * (count - 1)

                if count == 0:
                    continue

                adjacent_files = tuple(
                    candidate
                    for candidate in (file_index - 1, file_index + 1)
                    if 0 <= candidate < 8
                )
                if not any(file_counts[candidate] for candidate in adjacent_files):
                    score -= sign * 10 * count

            for square in pawns:
                file_index = chess.square_file(square)
                rank_index = chess.square_rank(square)
                advancement = (
                    rank_index if color == chess.WHITE else 7 - rank_index
                )
                is_passed = True

                for enemy_square in enemy_pawns:
                    enemy_file = chess.square_file(enemy_square)
                    enemy_rank = chess.square_rank(enemy_square)
                    enemy_relative_rank = (
                        enemy_rank
                        if color == chess.WHITE
                        else 7 - enemy_rank
                    )
                    if (
                        abs(enemy_file - file_index) <= 1
                        and enemy_relative_rank > advancement
                    ):
                        is_passed = False
                        break

                if is_passed:
                    score += sign * (10 + advancement * advancement * 3)

        self._store_pawn_structure_score(key, score)
        return score

    def _pawn_structure_key(self, position: chess.Board) -> int:
        pawn_position = chess.Board(None)
        for square, piece in position.piece_map().items():
            if piece.piece_type == chess.PAWN:
                pawn_position.set_piece_at(square, piece)
        return chess.polyglot.zobrist_hash(pawn_position)

    def _king_safety_evaluation(self, position: chess.Board) -> int:
        score = 0
        for color in (chess.WHITE, chess.BLACK):
            king_square = position.king(color)
            if king_square is None:
                continue

            sign = 1 if color == chess.WHITE else -1
            forward = 1 if color == chess.WHITE else -1
            king_file = chess.square_file(king_square)
            king_rank = chess.square_rank(king_square)
            shield_pawns = 0

            for file_index in range(max(0, king_file - 1), min(7, king_file + 1) + 1):
                shield_rank = king_rank + forward
                if 0 <= shield_rank < 8:
                    shield_square = chess.square(file_index, shield_rank)
                    piece = position.piece_at(shield_square)
                    if (
                        piece is not None
                        and piece.piece_type == chess.PAWN
                        and piece.color == color
                    ):
                        shield_pawns += 1

            enemy = not color
            king_ring = chess.BB_KING_ATTACKS[king_square]
            attackers = len(position.attackers(enemy, king_square))
            ring_attackers = sum(
                len(position.attackers(enemy, square))
                for square in chess.SquareSet(king_ring)
            )
            score += sign * (
                shield_pawns * 12
                - min(8, attackers) * 8
                - min(16, ring_attackers) * 2
            )
        return score

    def _mobility_evaluation(self, position: chess.Board) -> int:
        score = 0
        for color in (chess.WHITE, chess.BLACK):
            sign = 1 if color == chess.WHITE else -1
            own_occupancy = position.occupied_co[color]
            mobility = 0

            for square, piece in position.piece_map().items():
                if piece.color != color or piece.piece_type == chess.KING:
                    continue
                targets = position.attacks(square) & ~own_occupancy
                mobility += min(14, len(targets))

            score += sign * mobility * 2
        return score

    def _score_for_side(self, position: chess.Board) -> int:
        white_score = self._evaluate_components(position).total_cp
        return white_score if position.turn == chess.WHITE else -white_score

    def _root_static_score(
        self,
        position: chess.Board,
        move: chess.Move,
    ) -> int:
        root_color = position.turn
        position.push(move)
        try:
            white_score = self._evaluate_components(position).total_cp
            return white_score if root_color == chess.WHITE else -white_score
        finally:
            position.pop()

    def _terminal_score(
        self,
        position: chess.Board,
        ply: int,
    ) -> int | None:
        outcome = position.outcome(claim_draw=True)
        if outcome is None:
            return None
        if outcome.winner is None:
            return 0
        if outcome.winner == position.turn:
            return _MATE_SCORE - ply
        return -_MATE_SCORE + ply

    def _move_order_score(
        self,
        position: chess.Board,
        move: chess.Move,
        ply: int,
        tt_move: chess.Move | None,
    ) -> int:
        if move == tt_move:
            return 2_000_000

        if move.promotion is not None:
            return 1_500_000 + _PIECE_VALUES[move.promotion]

        if position.is_capture(move):
            captured_value = self._captured_piece_value(position, move)
            moving_piece = position.piece_at(move.from_square)
            moving_value = (
                _PIECE_VALUES[moving_piece.piece_type]
                if moving_piece is not None
                else 0
            )
            return (
                1_000_000
                + self._static_exchange_evaluation(position, move) * 16
                + captured_value * 8
                - moving_value
            )

        killers = self._killer_moves_for(ply)
        if move in killers:
            return 800_000 - killers.index(move) * 10_000

        history_key = (
            position.turn,
            move.from_square,
            move.to_square,
            move.promotion,
        )
        return self._get_history_score(history_key)

    def _record_killer(self, ply: int, move: chess.Move) -> None:
        def operation() -> None:
            killers = self._killer_moves.get(ply, ())
            if move not in killers:
                self._killer_moves[ply] = (move, *killers[:1])

        self._run_cache_operation(operation)

    def _get_transposition_entry(
        self,
        key: int,
    ) -> _TranspositionEntry | None:
        def operation() -> _TranspositionEntry | None:
            entry = self._transposition_table.get(key)
            if entry is not None:
                self._transposition_table.move_to_end(key)
            return entry

        return self._run_cache_operation(operation)

    def _get_pawn_structure_score(self, key: int) -> int | None:
        return self._run_cache_operation(
            lambda: self._pawn_structure_cache.get(key)
        )

    def _store_pawn_structure_score(self, key: int, score: int) -> None:
        self._run_cache_operation(
            lambda: self._pawn_structure_cache.__setitem__(key, score)
        )

    def _get_history_score(
        self,
        key: tuple[chess.Color, int, int, int | None],
    ) -> int:
        return self._run_cache_operation(
            lambda: self._history_scores.get(key, 0)
        )

    def _increase_history_score(
        self,
        key: tuple[chess.Color, int, int, int | None],
        increment: int,
    ) -> None:
        def operation() -> None:
            self._history_scores[key] = (
                self._history_scores.get(key, 0) + increment
            )

        self._run_cache_operation(operation)

    def _killer_moves_for(self, ply: int) -> tuple[chess.Move, ...]:
        return self._run_cache_operation(
            lambda: self._killer_moves.get(ply, ())
        )

    def _captured_piece_value(
        self,
        position: chess.Board,
        move: chess.Move,
    ) -> int:
        if position.is_en_passant(move):
            return _PIECE_VALUES[chess.PAWN]
        captured_piece = position.piece_at(move.to_square)
        if captured_piece is None:
            return 0
        return _PIECE_VALUES[captured_piece.piece_type]

    def _static_exchange_evaluation(
        self,
        position: chess.Board,
        move: chess.Move,
    ) -> int:
        if not position.is_capture(move):
            return 0

        captured_value = self._captured_piece_value(position, move)
        promotion_gain = (
            _PIECE_VALUES[move.promotion] - _PIECE_VALUES[chess.PAWN]
            if move.promotion is not None
            else 0
        )
        after = position.copy(stack=False)
        after.push(move)
        return (
            captured_value
            + promotion_gain
            - self._best_exchange(after, move.to_square)
        )

    def _best_exchange(
        self,
        position: chess.Board,
        target_square: chess.Square,
    ) -> int:
        target_piece = position.piece_at(target_square)
        if target_piece is None:
            return 0

        capturing_moves = [
            move
            for move in position.legal_moves
            if move.to_square == target_square and position.is_capture(move)
        ]
        if not capturing_moves:
            return 0

        capturing_moves.sort(
            key=lambda move: (
                _PIECE_VALUES[
                    position.piece_type_at(move.from_square) or chess.KING
                ],
                move.uci(),
            )
        )
        move = capturing_moves[0]
        promotion_gain = (
            _PIECE_VALUES[move.promotion] - _PIECE_VALUES[chess.PAWN]
            if move.promotion is not None
            else 0
        )
        after = position.copy(stack=False)
        after.push(move)
        return max(
            0,
            _PIECE_VALUES[target_piece.piece_type]
            + promotion_gain
            - self._best_exchange(after, target_square),
        )

    def _store_transposition_entry(
        self,
        key: int,
        entry: _TranspositionEntry,
    ) -> None:
        def operation() -> None:
            existing = self._transposition_table.get(key)
            if existing is not None and existing.depth > entry.depth:
                return

            if existing is not None:
                self._transposition_entry_bytes -= self._entry_size(
                    key,
                    existing,
                )

            self._transposition_table[key] = entry
            self._transposition_table.move_to_end(key)
            self._transposition_entry_bytes += self._entry_size(key, entry)

            while (
                len(self._transposition_table) > _MAX_TRANSPOSITION_ENTRIES
                or self._transposition_table_bytes() > _MAX_TRANSPOSITION_BYTES
            ):
                evicted_key, evicted_entry = self._transposition_table.popitem(
                    last=False
                )
                self._transposition_entry_bytes -= self._entry_size(
                    evicted_key,
                    evicted_entry,
                )

        self._run_cache_operation(operation)

    def _transposition_table_bytes(self) -> int:
        return (
            getsizeof(self._transposition_table)
            + self._transposition_entry_bytes
        )

    @staticmethod
    def _entry_size(
        key: int,
        entry: _TranspositionEntry,
    ) -> int:
        return (
            getsizeof(key)
            + getsizeof(entry)
            + getsizeof(entry.depth)
            + getsizeof(entry.score)
            + getsizeof(entry.bound)
            + (
                getsizeof(entry.best_move)
                if entry.best_move is not None
                else 0
            )
        )

    @staticmethod
    def _score_to_table(score: int, ply: int) -> int:
        if score >= _MATE_THRESHOLD:
            return score + ply
        if score <= -_MATE_THRESHOLD:
            return score - ply
        return score

    @staticmethod
    def _score_from_table(score: int, ply: int) -> int:
        if score >= _MATE_THRESHOLD:
            return score - ply
        if score <= -_MATE_THRESHOLD:
            return score + ply
        return score

    @staticmethod
    def _to_domain_move(move: chess.Move) -> ChessMove:
        promotion = (
            _PROMOTION_FROM_CHESS[move.promotion]
            if move.promotion is not None
            else None
        )
        return ChessMove(
            from_square=chess.square_name(move.from_square),
            to_square=chess.square_name(move.to_square),
            promotion=promotion,
        )

    def _result_for_direct_move(
        self,
        position: chess.Board,
        move: ChessMove,
        why: str,
    ) -> AiSearchCandidateResult:
        chess_move = chess.Move.from_uci(move.uci)
        analysis = AiMoveAnalysis(
            why=why,
            evaluation=self._evaluate_components(position),
            alternatives=(),
        )
        return AiSearchCandidateResult(
            move=self._to_domain_move(chess_move),
            analysis=analysis,
        )


def _reverse_uci(move: chess.Move) -> tuple[int, ...]:
    return tuple(-ord(character) for character in move.uci())


# 
