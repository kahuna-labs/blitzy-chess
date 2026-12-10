from __future__ import annotations

from ..models import BackendReadinessState, ParticipantConnectionState

__all__ = [
    "BackendStartupReadinessStateMachine",
    "RoomParticipantConnectionStateMachine",
]


class BackendStartupReadinessStateMachine:
    """Validates readiness transitions; the lifecycle controller owns the state."""

    @staticmethod
    def transition(
        current_state: BackendReadinessState,
        next_state: BackendReadinessState,
    ) -> BackendReadinessState:
        if current_state is BackendReadinessState.PENDING and next_state in (
            BackendReadinessState.READY,
            BackendReadinessState.FAILED,
        ):
            return next_state

        raise ValueError(
            f"Illegal backend readiness transition: "
            f"{current_state!r} -> {next_state!r}"
        )


class RoomParticipantConnectionStateMachine:
    """Validates connection transitions; the room manager owns the state."""

    @staticmethod
    def transition(
        current_state: ParticipantConnectionState,
        next_state: ParticipantConnectionState,
    ) -> ParticipantConnectionState:
        if (
            current_state is ParticipantConnectionState.CONNECTED
            and next_state is ParticipantConnectionState.DISCONNECTED
        ):
            return next_state

        if (
            current_state is ParticipantConnectionState.DISCONNECTED
            and next_state is ParticipantConnectionState.CONNECTED
        ):
            return next_state

        raise ValueError(
            f"Illegal participant connection transition: "
            f"{current_state!r} -> {next_state!r}"
        )
