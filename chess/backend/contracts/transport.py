from typing import Literal, Never, NotRequired, TypeAlias, TypedDict

from backend.models import AiDifficultyTier, ChessColor, PromotionPiece


class _EmptyObject(TypedDict):
    pass


_RequestHeaders = TypedDict(
    "_RequestHeaders",
    {"X-Request-ID": NotRequired[str]},
)
_ResponseHeaders = TypedDict(
    "_ResponseHeaders",
    {"X-Request-ID": str},
)
_OtlpRequestHeaders = TypedDict(
    "_OtlpRequestHeaders",
    {"Content-Type": Literal["application/x-protobuf"]},
)


class _ChessMoveTransportPayload(TypedDict):
    fromSquare: str
    toSquare: str
    promotion: NotRequired[PromotionPiece]


class _ActiveSnapshotStatus(TypedDict):
    kind: Literal["active"]


class _CheckmateSnapshotStatus(TypedDict):
    kind: Literal["checkmate"]


class _StalemateSnapshotStatus(TypedDict):
    kind: Literal["stalemate"]


class _DrawSnapshotStatus(TypedDict):
    kind: Literal["draw"]


class _ResignationSnapshotStatus(TypedDict):
    kind: Literal["resignation"]


class _DisconnectForfeitSnapshotStatus(TypedDict):
    kind: Literal["disconnect_forfeit"]
    winnerColor: ChessColor


_GameSnapshotStatusTransport: TypeAlias = (
    _ActiveSnapshotStatus
    | _CheckmateSnapshotStatus
    | _StalemateSnapshotStatus
    | _DrawSnapshotStatus
    | _ResignationSnapshotStatus
    | _DisconnectForfeitSnapshotStatus
)


class GameSnapshotTransportPayload(TypedDict):
    session_id: str
    ply: int
    fen: str
    san_history: tuple[str, ...]
    last_move: _ChessMoveTransportPayload | None
    side_to_move: ChessColor
    status: _GameSnapshotStatusTransport


class _EvaluationComponentsCpTransport(TypedDict):
    materialCp: int
    pieceSquareCp: int
    pawnStructureCp: int
    kingSafetyCp: int
    mobilityCp: int
    totalCp: int


class _ScoredMoveAlternativeTransport(TypedDict):
    move: _ChessMoveTransportPayload
    scoreCp: int


class _AiMoveAnalysisTransport(TypedDict):
    why: str
    evaluation: _EvaluationComponentsCpTransport
    alternatives: tuple[_ScoredMoveAlternativeTransport, ...]


class _GameStartedMessage(TypedDict):
    type: Literal["started"]
    snapshot: GameSnapshotTransportPayload


class _GameStartFailedMessage(TypedDict):
    type: Literal["start_failed"]
    code: str


class _GameSnapshotMessage(TypedDict):
    type: Literal["snapshot"]
    snapshot: GameSnapshotTransportPayload


class _GameMoveRejectedMessage(TypedDict):
    type: Literal["move_rejected"]


class _GameAnalysisMessage(TypedDict):
    type: Literal["analysis"]
    sessionId: str
    ply: int
    analysis: _AiMoveAnalysisTransport


GameWebSocketServerMessage: TypeAlias = (
    _GameStartedMessage
    | _GameStartFailedMessage
    | _GameSnapshotMessage
    | _GameMoveRejectedMessage
    | _GameAnalysisMessage
)


class _GameMoveClientMessage(TypedDict):
    type: Literal["move"]
    session_id: str
    from_square: str
    to_square: str
    promotion: NotRequired[PromotionPiece]


class _GameStartClientMessage(TypedDict):
    type: Literal["start"]
    tier: AiDifficultyTier


class _GameResignClientMessage(TypedDict):
    type: Literal["resign"]


class _SelfPlayAdvanceClientMessage(TypedDict):
    type: Literal["self_play.advance"]
    session_id: str
    confirmed_ply: int


GameWebSocketClientMessage: TypeAlias = (
    _GameStartClientMessage
    | _GameMoveClientMessage
    | _GameResignClientMessage
    | _SelfPlayAdvanceClientMessage
)


class _RoomCreateClientMessage(TypedDict):
    v: Literal[1]
    type: Literal["room.create"]


class _RoomJoinClientMessage(TypedDict):
    v: Literal[1]
    type: Literal["room.join"]
    room_code: str


class _RoomMoveClientMessage(TypedDict):
    v: Literal[1]
    type: Literal["room.move"]
    from_square: str
    to_square: str
    promotion: NotRequired[PromotionPiece]


class _RoomResumeClientMessage(TypedDict):
    v: Literal[1]
    type: Literal["room.resume"]
    room_id: str
    participant_token: str


MultiplayerWebSocketClientMessage: TypeAlias = (
    _RoomCreateClientMessage
    | _RoomJoinClientMessage
    | _RoomMoveClientMessage
    | _RoomResumeClientMessage
)


MultiplayerRestoreFailureCode: TypeAlias = Literal[
    "invalid_token",
    "room_unavailable",
    "room_mismatch",
    "restore_expired",
    "read_denied",
]


class _RoomCreatedServerMessage(TypedDict):
    v: Literal[1]
    type: Literal["room.created"]
    room_id: str
    room_code: str
    participant_token: str


class _RoomJoinedServerMessage(TypedDict):
    v: Literal[1]
    type: Literal["room.joined"]
    room_id: str
    participant_token: str


class _RoomOperationFailedServerMessage(TypedDict):
    v: Literal[1]
    type: Literal["room.operation_failed"]


class RoomSnapshotValidation(TypedDict):
    v: Literal[1]
    type: Literal["room.snapshot"]
    room_id: str
    snapshot: GameSnapshotTransportPayload


class _RoomMoveRejectedServerMessage(TypedDict):
    v: Literal[1]
    type: Literal["room.move_rejected"]


class RoomRestoreFailureValidation(TypedDict):
    v: Literal[1]
    type: Literal["room.restore_failed"]
    room_id: str
    code: MultiplayerRestoreFailureCode


MultiplayerWebSocketServerMessage: TypeAlias = (
    _RoomCreatedServerMessage
    | _RoomJoinedServerMessage
    | _RoomOperationFailedServerMessage
    | RoomSnapshotValidation
    | _RoomMoveRejectedServerMessage
    | RoomRestoreFailureValidation
)


class DashboardTemplateGetMessage(TypedDict):
    type: Literal["dashboard_template.get"]
    request_id: str


DashboardTemplateRequestValidation: TypeAlias = DashboardTemplateGetMessage


class _DashboardTemplateResultMessage(TypedDict):
    type: Literal["dashboard_template.result"]
    request_id: str
    content: str


class _DashboardTemplateFailureMessage(TypedDict):
    type: Literal["dashboard_template.failure"]
    request_id: str
    code: str


DashboardTemplateResponseMessage: TypeAlias = (
    _DashboardTemplateResultMessage | _DashboardTemplateFailureMessage
)
DashboardTemplateResponseValidation: TypeAlias = DashboardTemplateResponseMessage


class _ReadyReadinessResponse(TypedDict):
    status: Literal["ready"]


class _PendingOrFailedReadinessResponse(TypedDict):
    status: Literal["pending", "failed"]


class _ReadinessReadyValidation(TypedDict):
    statusCode: Literal[200]
    body: _ReadyReadinessResponse


class _ReadinessUnavailableValidation(TypedDict):
    statusCode: Literal[503]
    body: _PendingOrFailedReadinessResponse


ReadinessResponseValidation: TypeAlias = (
    _ReadinessReadyValidation | _ReadinessUnavailableValidation
)


class RoomJoinValidation(TypedDict):
    room_code: str
    requiredLength: Literal[6]
    characterSet: Literal["unrestricted"]


class RoomResumeValidation(TypedDict):
    room_id: str
    participant_token: str


class MultiplayerEnvelopeValidation(TypedDict):
    v: Literal[1]
    type: Literal["room.create", "room.join", "room.move", "room.resume"]


WebSocketFrameSerialization: TypeAlias = Literal["JSON"]
HttpJsonSerialization: TypeAlias = Literal["application/json"]


class OtlpTraceWireFormat(TypedDict):
    encoding: Literal["protobuf"]
    contentType: Literal["application/x-protobuf"]


class PrometheusMetricsWireFormat(TypedDict):
    encoding: Literal["Prometheus exposition text"]
    contentType: Literal["CONTENT_TYPE_LATEST"]


class SyzygyArtifactWireFormat(TypedDict):
    encoding: Literal["binary file bytes"]
    artifactExtensions: tuple[Literal[".rtbw"], Literal[".rtbz"]]


class _HealthRequestHeaders(TypedDict):
    X_Request_ID: NotRequired[str]


class GET_health(TypedDict):
    method: Literal["GET"]
    path: Literal["/health"]
    pathParams: _EmptyObject
    queryParams: _EmptyObject
    requestHeaders: _RequestHeaders
    requestBody: Never
    responseHeaders: _ResponseHeaders
    responseStatus: Literal[200, 500]
    responseBody: object


class _ApiReadyResponseHeaders(TypedDict):
    X_Request_ID: str


class GET_api_ready(TypedDict):
    method: Literal["GET"]
    path: Literal["/api/ready"]
    pathParams: _EmptyObject
    queryParams: _EmptyObject
    requestHeaders: _RequestHeaders
    requestBody: Never
    responseHeaders: _ResponseHeaders
    responses: ReadinessResponseValidation


class _InitialLoadReadyBody(TypedDict):
    status: Literal["ready"]


class _InitialLoadResponseHeaders(TypedDict):
    X_Request_ID: str


class GET_api_initial_load(TypedDict):
    method: Literal["GET"]
    path: Literal["/api/initial-load"]
    pathParams: _EmptyObject
    queryParams: _EmptyObject
    requestHeaders: _RequestHeaders
    requestBody: Never
    responseHeaders: _ResponseHeaders
    responseStatus: Literal[200]
    responseBody: _InitialLoadReadyBody


class InitialLoadResponseValidation(TypedDict):
    statusCode: Literal[200]
    body: _InitialLoadReadyBody


class GET_metrics(TypedDict):
    method: Literal["GET"]
    path: Literal["/metrics"]
    pathParams: _EmptyObject
    queryParams: _EmptyObject
    requestBody: Never
    responseStatus: Literal[200, 500]
    responseBody: str
    successContentType: Literal["CONTENT_TYPE_LATEST"]


class POST_internal_otel_v1_traces(TypedDict):
    method: Literal["POST"]
    path: Literal["/internal/otel/v1/traces"]
    pathParams: _EmptyObject
    queryParams: _EmptyObject
    requestHeaders: _OtlpRequestHeaders
    requestBody: bytes
    responseBody: bytes


class _DashboardTemplateRequestValidation(TypedDict):
    type: Literal["dashboard_template.get"]
    request_id: str


class WebSocket_observability(TypedDict):
    kind: Literal["WebSocket"]
    path: Literal["/ws/observability"]
    serialization: Literal["JSON frames"]
    clientMessages: DashboardTemplateGetMessage
    serverMessages: DashboardTemplateResponseMessage


class CorrelationHeaderValidation(TypedDict):
    requestHeader: _RequestHeaders
    responseHeader: _ResponseHeaders


class _BuiltFrontendRootInterface(TypedDict):
    method: Literal["GET"]
    path: Literal["/"]
    pathParams: _EmptyObject
    queryParams: _EmptyObject
    requestBody: Never
    responseBody: str


class _BuiltFrontendAssetPathParams(TypedDict):
    asset_path: str


class _BuiltFrontendAssetInterface(TypedDict):
    method: Literal["GET"]
    path: Literal["/assets/{asset_path:path}"]
    pathParams: _BuiltFrontendAssetPathParams
    queryParams: _EmptyObject
    requestBody: Never
    responseBody: bytes


class _BuiltFrontendSelfPlayInterface(TypedDict):
    method: Literal["GET"]
    path: Literal["/self-play"]
    pathParams: _EmptyObject
    queryParams: _EmptyObject
    requestBody: Never
    responseBody: str


BuiltFrontendStaticInterface: TypeAlias = (
    _BuiltFrontendRootInterface
    | _BuiltFrontendAssetInterface
    | _BuiltFrontendSelfPlayInterface
)


class _SyzygyArtifactPathParams(TypedDict):
    filename: str


class GET_lichess_syzygy_artifact(TypedDict):
    method: Literal["GET"]
    path: Literal[
        "https://tablebase.lichess.ovh/tables/standard/3-4-5/{filename}"
    ]
    pathParams: _SyzygyArtifactPathParams
    queryParams: _EmptyObject
    requestBody: Never
    responseBody: bytes


class SyzygyArtifactDownloadValidation(TypedDict):
    filename: str
    selectedBy: Literal["checked-in manifest"]
    allowedExtensions: tuple[Literal[".rtbw"], Literal[".rtbz"]]


class _WebSocketGameInterface(TypedDict):
    kind: Literal["WebSocket"]
    path: Literal["/ws/game"]
    serialization: Literal["JSON frames"]
    clientMessages: GameWebSocketClientMessage
    serverMessages: GameWebSocketServerMessage


class _WebSocketMultiplayerInterface(TypedDict):
    kind: Literal["WebSocket"]
    path: Literal["/ws/multiplayer"]
    serialization: Literal["JSON frames"]
    clientMessages: MultiplayerWebSocketClientMessage
    serverMessages: MultiplayerWebSocketServerMessage


class _MultiplayerRestoreFailureValidation(TypedDict):
    v: Literal[1]
    type: Literal["room.restore_failed"]
    room_id: str
    code: MultiplayerRestoreFailureCode


class _DashboardTemplateResponseValidationResult(TypedDict):
    type: Literal["dashboard_template.result"]
    request_id: str
    content: str


class _DashboardTemplateResponseValidationFailure(TypedDict):
    type: Literal["dashboard_template.failure"]
    request_id: str
    code: str
