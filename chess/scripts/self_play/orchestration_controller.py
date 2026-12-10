from __future__ import annotations

import asyncio
import json
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import NoReturn, Protocol, TypedDict
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request, urlopen
from uuid import UUID

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    WebSocket,
    async_playwright,
)

from .artifacts_data_access import SelfPlayArtifactsDataAccessManager
from .configuration import SelfPlayOrchestrationRuntimeConfiguration
from .domain_models import (
    AiMoveAnalysis,
    ChessColor,
    ChessMove,
    ConfirmedAiMoveAnalysis,
    EvaluationComponentsCp,
    GameSnapshotStatus,
    GameSnapshotStatusKind,
    PromotionPiece,
    ScoredMoveAlternative,
)
from .failure_classification import FailureClass
from .failure_contracts import FailureHandlingContract, RuntimeFailure
from .http_correlation_context import HttpCorrelationContextFactory
from .http_response_outcome import (
    HttpResponseOutcomeInterpreter,
    HttpResponseStatusOutcomeEnvelope,
)
from .shared_runtime_config import SharedRuntimeConfig_B


_SELF_PLAY_VIEW_SELECTOR = "#self-play-view[data-session-id][data-confirmed-ply]"


@dataclass(frozen=True, slots=True)
class _HttpResponseStatusView:
    status_code: int


@dataclass(frozen=True, slots=True)
class _ObservedSnapshot:
    session_id: str
    ply: int
    status: GameSnapshotStatus


@dataclass(frozen=True, slots=True)
class _ReceivedAnalysis:
    confirmed: ConfirmedAiMoveAnalysis
    received_at: float


class _CaptureHandles(TypedDict):
    context: BrowserContext
    page: Page


class _BackendApplicationLifecycle(Protocol):
    async def startBackendApplication(self) -> None: ...

    async def stopBackendApplication(self) -> None: ...


_ReadinessOutcome = HttpResponseStatusOutcomeEnvelope | Exception


def _object(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise TypeError(f"{name} must be a JSON object.")

    result: dict[str, object] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise TypeError(f"{name} keys must be strings.")
        result[key] = item
    return result


def _string(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string.")
    return value


def _integer(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{name} must be an integer.")
    return value


def _ply(value: object, name: str) -> int:
    result = _integer(value, name)
    if result < 0:
        raise ValueError(f"{name} must not be negative.")
    return result


def _session_id(value: object, name: str) -> str:
    return str(UUID(_string(value, name)))


def _parse_move(value: object) -> ChessMove:
    move = _object(value, "move")
    from_square = _string(move["fromSquare"], "move.fromSquare")
    to_square = _string(move["toSquare"], "move.toSquare")

    promotion: PromotionPiece | None
    if "promotion" not in move or move["promotion"] is None:
        promotion = None
    else:
        promotion = PromotionPiece(_string(move["promotion"], "move.promotion"))

    return ChessMove(
        from_square=from_square,
        to_square=to_square,
        promotion=promotion,
    )


def _parse_analysis(value: object) -> AiMoveAnalysis:
    analysis = _object(value, "analysis")
    evaluation_data = _object(analysis["evaluation"], "analysis.evaluation")
    evaluation = EvaluationComponentsCp(
        material_cp=_integer(evaluation_data["materialCp"], "materialCp"),
        piece_square_cp=_integer(
            evaluation_data["pieceSquareCp"],
            "pieceSquareCp",
        ),
        pawn_structure_cp=_integer(
            evaluation_data["pawnStructureCp"],
            "pawnStructureCp",
        ),
        king_safety_cp=_integer(
            evaluation_data["kingSafetyCp"],
            "kingSafetyCp",
        ),
        mobility_cp=_integer(evaluation_data["mobilityCp"], "mobilityCp"),
        total_cp=_integer(evaluation_data["totalCp"], "totalCp"),
    )

    alternatives_data = analysis["alternatives"]
    if not isinstance(alternatives_data, list):
        raise TypeError("analysis.alternatives must be a JSON array.")

    alternatives = tuple(
        ScoredMoveAlternative(
            move=_parse_move(_object(item, "alternative")["move"]),
            score_cp=_integer(
                _object(item, "alternative")["scoreCp"],
                "alternative.scoreCp",
            ),
        )
        for item in alternatives_data
    )

    return AiMoveAnalysis(
        why=_string(analysis["why"], "analysis.why"),
        evaluation=evaluation,
        alternatives=alternatives,
    )


def _parse_snapshot(value: object) -> _ObservedSnapshot:
    snapshot = _object(value, "snapshot")
    session_id = _session_id(snapshot["session_id"], "snapshot.session_id")
    ply = _ply(snapshot["ply"], "snapshot.ply")

    status_data = _object(snapshot["status"], "snapshot.status")
    status_kind = GameSnapshotStatusKind(
        _string(status_data["kind"], "snapshot.status.kind")
    )

    winner_color: ChessColor | None
    if "winnerColor" not in status_data:
        winner_color = None
    else:
        winner_color = ChessColor(
            _string(status_data["winnerColor"], "snapshot.status.winnerColor")
        )

    status = GameSnapshotStatus(
        kind=status_kind,
        winner_color=winner_color,
    )
    return _ObservedSnapshot(
        session_id=session_id,
        ply=ply,
        status=status,
    )


class SelfPlayOrchestrationController:
    def __init__(
        self,
        shared_runtime_config: SharedRuntimeConfig_B,
        application_lifecycle: _BackendApplicationLifecycle,
        http_correlation_context_factory: HttpCorrelationContextFactory,
        http_response_outcome_interpreter: HttpResponseOutcomeInterpreter,
        artifacts_data_access_manager: SelfPlayArtifactsDataAccessManager,
        failure_handling: FailureHandlingContract,
    ) -> None:
        self._shared_runtime_config = shared_runtime_config
        self._application_lifecycle = application_lifecycle
        self._http_correlation_context_factory = http_correlation_context_factory
        self._http_response_outcome_interpreter = http_response_outcome_interpreter
        self._artifacts_data_access_manager = artifacts_data_access_manager
        self._failure_handling = failure_handling

        self._configuration: SelfPlayOrchestrationRuntimeConfiguration | None = None
        self._readiness_body: bytes | None = None
        self._readiness_succeeded = False
        self._correlation_id: str | None = None

        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._recording_directory: tempfile.TemporaryDirectory[str] | None = None
        self._capture_active = False
        self._view_ready = False
        self._analysis_listener_ready = False
        self._playback_gate_released = False

        self._active_session_id: str | None = None
        self._observed_confirmed_plies: set[tuple[str, int]] = set()
        self._observed_raw_session_ids: dict[tuple[str, int], str] = {}
        self._visible_since: dict[tuple[str, int], float] = {}
        self._last_observed_key: tuple[str, int] | None = None
        self._snapshots: dict[tuple[str, int], GameSnapshotStatus] = {}
        self._analysis_records: list[_ReceivedAnalysis] = []
        self._browser_event_failure: Exception | None = None
        self._run_started_at: float | None = None
        self._terminal_snapshot_key: tuple[str, int] | None = None

        self._video_artifact_path: Path | None = None
        self._transcript_artifact_path: Path | None = None
        self._transcript_written = False
        self._backend_application_started = False
        self._run_outcome: str | None = None
        self._outcome_reported = False
        self._operation = "startup"

    async def run(self, transcript_destination: Path) -> None:
        self._run_started_at = monotonic()
        try:
            self._operation = "configuration"
            #  SharedRuntimeConfig_B reads shared/config.json; the
            # supplied resource path and required self-play values must agree.
            self._configuration = self._shared_runtime_config.load_and_validate()

            self._operation = "backend_startup"
            await self._application_lifecycle.startBackendApplication()
            self._backend_application_started = True

            await self.await_readiness()
            await self.start_browser()
            self.releasePlaybackGate()
            await self._run_playback()

            self._operation = "artifact_video_conversion"
            context = self._context
            if context is None:
                raise RuntimeError("The self-play recording context is unavailable.")
            converted_mp4 = await self.finalizeCaptureAndConvertVideo(
                self._require_page(),
                context,
            )
            await self.writeVideoArtifact(converted_mp4)

            await self.assembleAndWriteTranscript(transcript_destination)
            await self.verifyCompletionAndReportSuccess()
        except Exception as error:
            await self.handleRequiredRunFailure(error)
        finally:
            await self.shutdown()

    async def requestReadiness(self) -> _ReadinessOutcome:
        #  GET /api/ready is sent with the
        # request-scoped correlation header; response body evaluation stays here.
        if self._configuration is None:
            self._operation = "configuration"
            self._configuration = self._shared_runtime_config.load_and_validate()

        headers = self._http_correlation_context_factory.createHeaders()
        self._correlation_id = headers["X-Request-ID"]
        readiness_url = urljoin(
            self._configuration.application_address.rstrip("/") + "/",
            "/api/ready",
        )

        try:
            response = await asyncio.to_thread(
                self._request_readiness_sync,
                readiness_url,
                headers,
            )
        except Exception as error:
            self._readiness_body = None
            return self._http_response_outcome_interpreter.classify(error)

        self._readiness_body = response[1]
        status_view = _HttpResponseStatusView(status_code=response[0])
        return self._http_response_outcome_interpreter.classify(status_view)

    @staticmethod
    def _request_readiness_sync(
        url: str,
        headers: dict[str, str] | object,
    ) -> tuple[int, bytes]:
        request = Request(
            url,
            headers=dict(headers),  # type: ignore[arg-type]
            method="GET",
        )
        try:
            with urlopen(request) as response:
                return response.status, response.read()
        except HTTPError as response:
            with response:
                return response.code, response.read()

    async def handleReadinessOutcome(self, outcome: _ReadinessOutcome) -> None:
        #  Only HTTP 200 with the exact ready JSON body releases
        # the readiness gate; HTTP status and body retain separate meanings.
        self._operation = "readiness_gate"
        if isinstance(outcome, Exception):
            await self._fail_required(outcome, "readiness_transport")

        if outcome.status_code != 200:
            await self._fail_required(
                RuntimeError(
                    f"Readiness returned HTTP status {outcome.status_code}."
                ),
                "readiness_status",
            )

        body = self._readiness_body
        if body is None:
            await self._fail_required(
                RuntimeError("The readiness response body is unavailable."),
                "readiness_body",
            )

        try:
            decoded: object = json.loads(body)
        except Exception as error:
            await self._fail_required(error, "readiness_body")

        if not isinstance(decoded, dict) or decoded != {"status": "ready"}:
            await self._fail_required(
                RuntimeError("Readiness body was not exactly {'status': 'ready'}."),
                "readiness_body",
            )

        self._readiness_succeeded = True

    async def await_readiness(self) -> None:
        outcome = await self.requestReadiness()
        await self.handleReadinessOutcome(outcome)

    async def start_browser(self) -> None:
        #  The configured address, tier, and visible-move delay
        # come from the canonical validated runtime configuration.
        if self._configuration is None:
            self._configuration = self._shared_runtime_config.load_and_validate()

        if not self._readiness_succeeded:
            raise RuntimeError("Browser startup is blocked until readiness succeeds.")

        self._operation = "browser_startup"
        playwright = await async_playwright().start()
        self._playwright = playwright
        self._browser = await playwright.chromium.launch()
        self._recording_directory = tempfile.TemporaryDirectory(
            prefix="self-play-recording-"
        )

        handles = await self.startCaptureBeforePlayback(
            self._browser,
            self._recording_directory.name,
        )
        self._context = handles["context"]
        self._page = handles["page"]

        # SelfPlayView owns game-socket setup and the configured-tier startup
        # path. Its confirmed-ply marker is the readiness signal.

    async def waitForSelfPlayView(
        self,
        page: Page,
        applicationAddress: str,
    ) -> None:
        #  Navigation completion is not view readiness; the
        # application-defined confirmed-ply marker is required.
        self._operation = "view_wait"
        view_url = urljoin(
            applicationAddress.rstrip("/") + "/",
            "self-play?mode=recording",
        )
        try:
            await page.goto(view_url)
            await page.wait_for_selector(_SELF_PLAY_VIEW_SELECTOR)
        except Exception as error:
            await self.handleViewWaitFailure(error)
            raise

        self._view_ready = True

    async def handleViewWaitFailure(self, error: object) -> None:
        self._operation = "view_wait"
        await self.handleRequiredRunFailure(error)

    def attachAnalysisFrameListener(self, page: Page) -> None:
        #  Register before navigation/playback so the page-level
        # event observes the existing /ws/game connection from its creation.
        page.on("websocket", self._on_websocket)
        self._analysis_listener_ready = True

    def _on_websocket(self, websocket: WebSocket) -> None:
        if "/ws/game" in websocket.url:
            websocket.on("framereceived", self._on_websocket_frame)

    def _on_websocket_frame(self, frame: str | bytes) -> None:
        try:
            self.collectAnalysisFrame(frame)
        except Exception as error:
            self._browser_event_failure = error

    def collectAnalysisFrame(self, frame: str | bytes) -> None:
        #  Analysis and snapshots are decoded from received JSON;
        # commentary and authoritative game state are never synthesized here.
        received_at = monotonic()
        frame_text = frame.decode("utf-8") if isinstance(frame, bytes) else frame
        raw_message: object = json.loads(frame_text)
        message = _object(raw_message, "game WebSocket message")
        message_type = _string(message["type"], "message.type")

        if message_type in ("started", "snapshot"):
            snapshot = _parse_snapshot(message["snapshot"])
            self._snapshots[(snapshot.session_id, snapshot.ply)] = snapshot.status
            return

        if message_type == "start_failed":
            code = _string(message["code"], "message.code")
            self._browser_event_failure = RuntimeError(
                f"Game start failed with code {code!r}."
            )
            return

        if message_type == "move_rejected":
            self._browser_event_failure = RuntimeError(
                "The backend rejected the self-play advancement request."
            )
            return

        if message_type == "analysis":
            session_id = _session_id(message["sessionId"], "message.sessionId")
            ply = _ply(message["ply"], "message.ply")
            analysis = _parse_analysis(message["analysis"])
            confirmed = ConfirmedAiMoveAnalysis(
                session_id=UUID(session_id),
                ply=ply,
                analysis=analysis,
            )

            key = (session_id, ply)
            if key not in self._snapshots:
                return
            if (
                self._active_session_id is not None
                and session_id != self._active_session_id
            ):
                return

            self._analysis_records.append(
                _ReceivedAnalysis(
                    confirmed=confirmed,
                    received_at=received_at,
                )
            )
            return

        raise ValueError(f"Unsupported game WebSocket message type: {message_type!r}")

    def handleConfirmedPlyObservation(
        self,
        sessionId: str,
        confirmedPly: int,
    ) -> None:
        #  DOM values are validated observation signals, not game
        # authority; visible time begins at the first observation of this ply.
        session_id = str(UUID(sessionId))
        if isinstance(confirmedPly, bool) or not isinstance(confirmedPly, int):
            raise TypeError("confirmedPly must be an integer.")
        if confirmedPly < 0:
            raise ValueError("confirmedPly must not be negative.")

        key = (session_id, confirmedPly)
        if self._active_session_id != session_id:
            self._active_session_id = session_id
            self._analysis_records = [
                record
                for record in self._analysis_records
                if str(record.confirmed.session_id) == session_id
            ]

        self._observed_confirmed_plies.add(key)
        self._observed_raw_session_ids[key] = sessionId
        self._visible_since.setdefault(key, monotonic())
        self._last_observed_key = key

    async def startCaptureBeforePlayback(
        self,
        browser: Browser,
        recordingDirectory: str,
    ) -> _CaptureHandles:
        #  Create a recording context and page first,
        # attach the listener before navigation, and keep the playback gate shut.
        if not self._readiness_succeeded:
            raise RuntimeError("Capture setup is blocked until readiness succeeds.")
        if self._configuration is None:
            self._configuration = self._shared_runtime_config.load_and_validate()

        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=recordingDirectory,
        )
        self._context = context
        page = await context.new_page()
        self._page = page
        self._capture_active = True

        self.attachAnalysisFrameListener(page)
        await self.waitForSelfPlayView(
            page,
            self._configuration.application_address,
        )
        return {"context": context, "page": page}

    def releasePlaybackGate(self) -> None:
        if not self._readiness_succeeded:
            raise RuntimeError("Playback is blocked until readiness succeeds.")
        if not self._view_ready:
            raise RuntimeError("Playback is blocked until the self-play view is ready.")
        if not self._analysis_listener_ready:
            raise RuntimeError("Playback is blocked until the frame listener is ready.")
        if not self._capture_active:
            raise RuntimeError("Playback is blocked until capture is active.")

        self._playback_gate_released = True

    async def advanceAfterVisibleDelay(
        self,
        sessionId: str,
        confirmedPly: int,
    ) -> None:
        #  Pace from the confirmed DOM observation with
        # monotonic time, then pass the original observed values to the bridge.
        if not self._playback_gate_released:
            raise RuntimeError("Playback advancement is blocked by the setup gate.")
        if self._configuration is None:
            raise RuntimeError("Validated self-play pacing configuration is unavailable.")

        session_id = str(UUID(sessionId))
        if isinstance(confirmedPly, bool) or not isinstance(confirmedPly, int):
            raise TypeError("confirmedPly must be an integer.")
        if confirmedPly < 0:
            raise ValueError("confirmedPly must not be negative.")

        key = (session_id, confirmedPly)
        observed_at = self._visible_since[key]
        delay_seconds = self._configuration.move_delay_ms / 1000.0

        while True:
            remaining = delay_seconds - (monotonic() - observed_at)
            if remaining <= 0:
                break
            await asyncio.sleep(remaining)

        page = self._require_page()
        await page.evaluate(
            "({session_id, confirmed_ply}) => "
            "window.__chessSelfPlay.advance(session_id, confirmed_ply)",
            {
                "session_id": sessionId,
                "confirmed_ply": confirmedPly,
            },
        )

    async def _run_playback(self) -> None:
        if not self._playback_gate_released:
            raise RuntimeError("Playback cannot start before all setup gates pass.")

        page = self._require_page()
        await page.wait_for_function(
            "() => document.querySelector("
            "'#self-play-view[data-session-id][data-confirmed-ply]'"
            ") !== null"
        )

        session_id, ply = await self._read_dom_marker(page)
        self.handleConfirmedPlyObservation(session_id, ply)

        while True:
            self._raise_browser_event_failure()
            key = (str(UUID(session_id)), ply)
            status = self._snapshots.get(key)
            if status is not None and status.kind is not GameSnapshotStatusKind.ACTIVE:
                self._terminal_snapshot_key = key
                return

            await self.advanceAfterVisibleDelay(session_id, ply)
            await page.wait_for_function(
                """previous => {
                    const node = document.querySelector(
                        "#self-play-view[data-session-id][data-confirmed-ply]"
                    );
                    return node !== null &&
                        (node.getAttribute("data-session-id") !== previous.session_id ||
                         node.getAttribute("data-confirmed-ply") !== previous.confirmed_ply);
                }""",
                arg={
                    "session_id": session_id,
                    "confirmed_ply": str(ply),
                },
            )

            self._raise_browser_event_failure()
            session_id, ply = await self._read_dom_marker(page)
            self.handleConfirmedPlyObservation(session_id, ply)

    @staticmethod
    async def _read_dom_marker(page: Page) -> tuple[str, int]:
        locator = page.locator(_SELF_PLAY_VIEW_SELECTOR)
        session_id = await locator.get_attribute("data-session-id")
        ply_value = await locator.get_attribute("data-confirmed-ply")
        if session_id is None:
            raise ValueError("The self-play DOM marker has no session ID.")
        if ply_value is None:
            raise ValueError("The self-play DOM marker has no confirmed ply.")
        return session_id, _ply(int(ply_value), "data-confirmed-ply")

    def _raise_browser_event_failure(self) -> None:
        error = self._browser_event_failure
        if error is not None:
            raise RuntimeError("A game WebSocket frame reported a run failure.") from error

    async def finalizeCaptureAndConvertVideo(
        self,
        page: Page,
        context: BrowserContext,
    ) -> bytes:
        #  Finalize the Playwright capture before passing its path
        # to the separate FFmpeg conversion operation.
        if self._terminal_snapshot_key is None:
            raise RuntimeError("Capture cannot be finalized before terminal playback.")

        video = page.video
        if video is None:
            raise RuntimeError("The recorded page has no Playwright video handle.")

        await page.close()
        if self._page is page:
            self._page = None
        await context.close()
        if self._context is context:
            self._context = None
        self._capture_active = False
        finalized_capture_path = await video.path()
        return await self.convertRecording(str(finalized_capture_path))

    async def convertRecording(self, finalizedCapturePath: str) -> bytes:
        #  FFmpeg receives only the finalized capture and must
        # produce an available MP4 output before conversion can succeed.
        input_path = Path(finalizedCapturePath)
        if not input_path.is_file():
            raise FileNotFoundError(f"Finalized capture does not exist: {input_path}")

        with tempfile.TemporaryDirectory(prefix="self-play-mp4-") as directory:
            output_path = Path(directory) / "converted.mp4"
            process = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-i",
                str(input_path),
                "-f",
                "mp4",
                "-y",
                str(output_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()
            if process.returncode != 0:
                raise RuntimeError(
                    "FFmpeg conversion failed: "
                    + stderr.decode("utf-8", errors="replace")
                )
            if not output_path.is_file():
                raise FileNotFoundError("FFmpeg did not create the MP4 output.")
            return output_path.read_bytes()

    async def writeVideoArtifact(self, convertedMp4: bytes) -> Path:
        #  Select the required UTC artifact path and delegate the
        # write; a normal manager return is the declared write-success signal.
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        destination = Path("backend/games") / f"self_play_{timestamp}.mp4"
        self._operation = "artifact_video_write"
        self._artifacts_data_access_manager.write_video_artifact(
            destination,
            convertedMp4,
        )
        self._video_artifact_path = destination
        return destination

    async def assembleAndWriteTranscript(self, destination: Path) -> None:
        #  Select only received analysis matching confirmed
        # session-and-ply observations, preserving the backend's alternative order.
        if self._run_started_at is None:
            raise RuntimeError("Transcript assembly requires a started self-play run.")
        if self._last_observed_key is None:
            raise RuntimeError("Transcript assembly requires a confirmed-ply observation.")

        terminal_status = self._snapshots.get(self._last_observed_key)
        if terminal_status is None or terminal_status.kind is GameSnapshotStatusKind.ACTIVE:
            raise RuntimeError("Transcript assembly requires terminal confirmed game state.")

        matching_records = [
            record
            for record in self._analysis_records
            if (
                str(record.confirmed.session_id),
                record.confirmed.ply,
            )
            in self._observed_confirmed_plies
        ]

        entries: list[tuple[str, ConfirmedAiMoveAnalysis]] = []
        for record in matching_records:
            elapsed_seconds = int(record.received_at - self._run_started_at)
            minutes, seconds = divmod(elapsed_seconds, 60)
            entries.append(
                (
                    f"{minutes:02d}:{seconds:02d}",
                    record.confirmed,
                )
            )

        lines = ["YouTube chapters", "00:00 Self-play", "", "Commentary"]
        chapter_timestamps = {"00:00"}
        for timestamp, confirmed in entries:
            if timestamp not in chapter_timestamps:
                lines.append(f"{timestamp} Ply {confirmed.ply}")
                chapter_timestamps.add(timestamp)

            analysis = confirmed.analysis
            evaluation = analysis.evaluation
            lines.extend(
                [
                    f"[{timestamp}] {analysis.why}",
                    (
                        "Evaluation (centipawns): "
                        f"material_cp={evaluation.material_cp}, "
                        f"piece_square_cp={evaluation.piece_square_cp}, "
                        f"pawn_structure_cp={evaluation.pawn_structure_cp}, "
                        f"king_safety_cp={evaluation.king_safety_cp}, "
                        f"mobility_cp={evaluation.mobility_cp}, "
                        f"total_cp={evaluation.total_cp}"
                    ),
                    "Alternatives:",
                ]
            )
            for index, alternative in enumerate(analysis.alternatives[:3], start=1):
                lines.append(
                    f"{index}. {alternative.move.uci} "
                    f"(score_cp={alternative.score_cp})"
                )
            lines.append("")

        transcript = "\n".join(lines) + "\n"
        self._operation = "artifact_transcript_write"
        self._artifacts_data_access_manager.write_transcript_artifact(
            destination,
            transcript,
        )
        self._transcript_artifact_path = destination
        self._transcript_written = True

    async def verifyCompletionAndReportSuccess(self) -> None:
        #  Success requires terminal confirmed game state and both
        # artifact writes to have completed through the artifact boundary.
        if self._last_observed_key is None:
            await self._fail_required(
                RuntimeError("No terminal confirmed self-play state was observed."),
                "completion_verification",
            )

        terminal_status = self._snapshots.get(self._last_observed_key)
        if terminal_status is None or terminal_status.kind is GameSnapshotStatusKind.ACTIVE:
            await self._fail_required(
                RuntimeError("The confirmed self-play game is not terminal."),
                "completion_verification",
            )
        if self._video_artifact_path is None:
            await self._fail_required(
                RuntimeError("The self-play video artifact was not created."),
                "completion_verification",
            )
        if not self._transcript_written or self._transcript_artifact_path is None:
            await self._fail_required(
                RuntimeError("The self-play transcript artifact was not created."),
                "completion_verification",
            )

        self._run_outcome = "succeeded"
        self._outcome_reported = True
        result = terminal_status.kind.value
        if terminal_status.winner_color is not None:
            result += f"; winner={terminal_status.winner_color.value}"
        print(
            "Self-play completed: "
            f"{result}; video={self._video_artifact_path}; "
            f"transcript={self._transcript_artifact_path}"
        )

    async def handleRequiredRunFailure(self, error: object) -> None:
        #  Report a required-operation failure before teardown;
        # shutdown errors use their own operation and do not replace this outcome.
        if not self._outcome_reported:
            self._run_outcome = "failed"
            self._outcome_reported = True
            self._report_failure(error, self._operation)
        await self.shutdown()

    async def shutdown(self) -> None:
        #  Close browser resources before stopping the backend started
        # by this run. Report shutdown failures without replacing the run outcome.
        shutdown_errors: list[tuple[str, Exception]] = []

        page = self._page
        self._page = None
        if page is not None:
            try:
                await page.close()
            except Exception as error:
                shutdown_errors.append(("shutdown.page_close", error))

        context = self._context
        self._context = None
        if context is not None:
            try:
                await context.close()
            except Exception as error:
                shutdown_errors.append(("shutdown.context_close", error))

        browser = self._browser
        self._browser = None
        if browser is not None:
            try:
                await browser.close()
            except Exception as error:
                shutdown_errors.append(("shutdown.browser_close", error))

        playwright = self._playwright
        self._playwright = None
        if playwright is not None:
            try:
                await playwright.stop()
            except Exception as error:
                shutdown_errors.append(("shutdown.playwright_stop", error))

        recording_directory = self._recording_directory
        self._recording_directory = None
        if recording_directory is not None:
            try:
                recording_directory.cleanup()
            except Exception as error:
                shutdown_errors.append(("shutdown.recording_cleanup", error))

        if self._backend_application_started:
            self._backend_application_started = False
            try:
                await self._application_lifecycle.stopBackendApplication()
            except Exception as error:
                shutdown_errors.append(("shutdown.backend_stop", error))

        for operation, error in shutdown_errors:
            if self._run_outcome is None:
                self._run_outcome = "failed"
            self._report_failure(error, operation)

    async def _fail_required(
        self,
        error: Exception,
        operation: str,
    ) -> NoReturn:
        self._operation = operation
        await self.handleRequiredRunFailure(error)
        raise error

    def _report_failure(self, error: object, operation: str) -> None:
        failure_class: FailureClass
        if operation == "configuration":
            failure_class = "configuration"
        elif operation.startswith("readiness"):
            failure_class = "transport"
        elif operation.startswith("artifact"):
            failure_class = "artifact_io"
        elif operation.startswith("backend") or operation.startswith("capture"):
            failure_class = "resource_initialization"
        elif operation.startswith("timeout"):
            failure_class = "timeout"
        else:
            failure_class = "worker"

        message = str(error)
        if self._correlation_id is None:
            failure: RuntimeFailure = {
                "class": failure_class,
                "operation": operation,
                "message": message,
            }
            self._failure_handling.logStructured(failure, {})
        else:
            failure = {
                "class": failure_class,
                "operation": operation,
                "message": message,
                "correlationId": self._correlation_id,
            }
            self._failure_handling.logStructured(
                failure,
                {"correlationId": self._correlation_id},
            )
        self._failure_handling.propagate(failure)

    def _require_page(self) -> Page:
        page = self._page
        if page is None:
            raise RuntimeError("The self-play browser page is unavailable.")
        return page


#
