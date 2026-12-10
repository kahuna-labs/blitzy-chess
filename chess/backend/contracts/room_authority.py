from collections.abc import Mapping
from typing import Protocol
from uuid import UUID

from ..models import (
    AuthoritativeMultiplayerRoomAggregate,
    RoomCodeAdmissionDecision,
    RoomMemberOperation,
    RoomMemberOperationDecision,
    RoomParticipantBinding,
    SixCharacterRoomCode,
)


class RoomCodeAdmission(Protocol):
    def EvaluateRoomCodeAdmission(
        self,
        requested_code: SixCharacterRoomCode,
        room_code_to_room: Mapping[SixCharacterRoomCode, UUID],
    ) -> RoomCodeAdmissionDecision:
        ...


class RoomOperationAuthority(Protocol):
    def evaluateRoomMemberOperationAuthority(
        self,
        participant: RoomParticipantBinding,
        room: AuthoritativeMultiplayerRoomAggregate,
        operation: RoomMemberOperation,
    ) -> RoomMemberOperationDecision:
        ...
