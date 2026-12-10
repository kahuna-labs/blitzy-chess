from collections.abc import Mapping
from uuid import UUID

from backend.contracts.room_authority import RoomCodeAdmission
from backend.models import (
    RoomCodeAdmissionDecision,
    SixCharacterRoomCode,
)


class RoomCodeAdmissionProducer(RoomCodeAdmission):
    def EvaluateRoomCodeAdmission(
        self,
        requested_code: SixCharacterRoomCode,
        room_code_to_room: Mapping[SixCharacterRoomCode, UUID],
    ) -> RoomCodeAdmissionDecision:
        if requested_code in room_code_to_room:
            return RoomCodeAdmissionDecision.PERMIT
        return RoomCodeAdmissionDecision.DENY
