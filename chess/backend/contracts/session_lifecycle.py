from backend.models import ChessSessionStatus


class AuthoritativeChessSessionLifecycleStateMachine:
    @staticmethod
    def transition(
        current_status: ChessSessionStatus,
        next_status: ChessSessionStatus,
    ) -> ChessSessionStatus:
        if current_status is ChessSessionStatus.ACTIVE and next_status in (
            ChessSessionStatus.CHECKMATE,
            ChessSessionStatus.STALEMATE,
            ChessSessionStatus.DRAW,
            ChessSessionStatus.RESIGNATION,
        ):
            return next_status

        raise ValueError(
            f"Illegal chess session status transition: "
            f"{current_status.value} -> {next_status.value}"
        )
