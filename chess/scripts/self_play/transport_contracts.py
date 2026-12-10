from typing import Callable, Literal, NoReturn, TypeAlias, TypedDict

from .domain_models import (
    AiMoveAnalysis as _AiMoveAnalysis,
    ChessColor as _ChessColor,
    ChessMove as _ChessMove,
    GameSnapshotStatus as _GameSnapshotStatus,
)


class GameSnapshotTransportPayload(TypedDict):
    session_id: str
    ply: int
    fen: str
    san_history: tuple[str, ...]
    last_move: _ChessMove | None
    side_to_move: _ChessColor
    status: _GameSnapshotStatus


class _StartedGameWebSocketServerMessage(TypedDict):
    type: Literal["started"]
    snapshot: GameSnapshotTransportPayload


class _StartFailedGameWebSocketServerMessage(TypedDict):
    type: Literal["start_failed"]
    code: str


class _SnapshotGameWebSocketServerMessage(TypedDict):
    type: Literal["snapshot"]
    snapshot: GameSnapshotTransportPayload


class _MoveRejectedGameWebSocketServerMessage(TypedDict):
    type: Literal["move_rejected"]


class _AnalysisGameWebSocketServerMessage(TypedDict):
    type: Literal["analysis"]
    # The UUID session identifier is serialized as a string at this boundary.
    sessionId: str
    ply: int
    analysis: _AiMoveAnalysis


GameWebSocketServerMessage: TypeAlias = (
    _StartedGameWebSocketServerMessage
    | _StartFailedGameWebSocketServerMessage
    | _SnapshotGameWebSocketServerMessage
    | _MoveRejectedGameWebSocketServerMessage
    | _AnalysisGameWebSocketServerMessage
)


_SelfPlayConfirmedPlyDomAttributes = TypedDict(
    "_SelfPlayConfirmedPlyDomAttributes",
    {
        "data-session-id": str,
        "data-confirmed-ply": str,
    },
)


class SelfPlayConfirmedPlyDomSignal(TypedDict):
    selector: Literal["#self-play-view[data-session-id][data-confirmed-ply]"]
    attributes: _SelfPlayConfirmedPlyDomAttributes


_EmptyParams = TypedDict("_EmptyParams", {})


class _BuiltFrontendRootInterface(TypedDict):
    method: Literal["GET"]
    path: Literal["/"]
    pathParams: _EmptyParams
    queryParams: _EmptyParams
    requestBody: NoReturn
    responseBody: str


class _AssetPathParams(TypedDict):
    asset_path: str


class _BuiltFrontendAssetInterface(TypedDict):
    method: Literal["GET"]
    path: Literal["/assets/{asset_path:path}"]
    pathParams: _AssetPathParams
    queryParams: _EmptyParams
    requestBody: NoReturn
    responseBody: bytes


class _BuiltFrontendSelfPlayInterface(TypedDict):
    method: Literal["GET"]
    path: Literal["/self-play"]
    pathParams: _EmptyParams
    queryParams: _EmptyParams
    requestBody: NoReturn
    responseBody: str


BuiltFrontendStaticInterface: TypeAlias = (
    _BuiltFrontendRootInterface
    | _BuiltFrontendAssetInterface
    | _BuiltFrontendSelfPlayInterface
)


_ChessSelfPlayBridge = TypedDict(
    "_ChessSelfPlayBridge",
    {"advance": Callable[[str, int], None]},
)
_WindowSelfPlayBridge = TypedDict(
    "_WindowSelfPlayBridge",
    {"__chessSelfPlay": _ChessSelfPlayBridge},
)


class SelfPlayAdvanceBrowserBridge(TypedDict):
    window: _WindowSelfPlayBridge


WebSocketFrameSerialization: TypeAlias = Literal["JSON"]
