from collections.abc import Awaitable, Callable
from typing import Protocol, TypeVar
from uuid import UUID

T = TypeVar("T")


class SearchCacheCoordinator(Protocol):
    def run_cache_operation(self, operation: Callable[[], T]) -> T:
        """Protect shared non-authoritative search-cache access."""
        ...


class RoomMutationCoordinator(Protocol):
    async def run_serialized(
        self,
        room_id: UUID,
        operation: Callable[[], Awaitable[T]],
    ) -> T:
        """Serialize room membership, restoration, and timeout transitions."""
        ...


class SessionMutationCoordinator(Protocol):
    async def run_serialized(
        self,
        session_id: UUID,
        operation: Callable[[], Awaitable[T]],
    ) -> T:
        """Serialize authoritative operations for one chess session."""
        ...
