from backend.contracts.room_authority import RoomOperationAuthority
from backend.models import (
    AuthoritativeMultiplayerRoomAggregate,
    RoomMemberOperation,
    RoomMemberOperationDecision,
    RoomParticipantBinding,
)


__all__ = ["RoomMembershipOperationAuthorityProducer"]


class RoomMembershipOperationAuthorityProducer(RoomOperationAuthority):
    """Decides room operations from the authoritative participant binding."""

    # 
    def evaluateRoomMemberOperationAuthority(
        self,
        participant: RoomParticipantBinding,
        room: AuthoritativeMultiplayerRoomAggregate,
        operation: RoomMemberOperation,
    ) -> RoomMemberOperationDecision:
        if operation not in (
            RoomMemberOperation.SUBMIT_ROOM_MOVE,
            RoomMemberOperation.READ_ROOM_STATE,
        ):
            return RoomMemberOperationDecision.DENY

        room_binding = room.participants.get(participant.participant_token)
        if room_binding is not None and room_binding == participant:
            return RoomMemberOperationDecision.PERMIT

        return RoomMemberOperationDecision.DENY
