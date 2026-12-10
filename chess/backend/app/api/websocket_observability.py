from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

from backend.contracts.transport import (
    DashboardTemplateGetMessage,
    DashboardTemplateResponseMessage,
)

if TYPE_CHECKING:
    from backend.app.observability.instrumentation import (
        ObservabilityInstrumentationController,
    )


__all__ = ["ObservabilityWebSocketEndpoint"]


class ObservabilityWebSocketEndpoint:
    def __init__(
        self,
        instrumentation_controller: ObservabilityInstrumentationController,
    ) -> None:
        self._instrumentation_controller = instrumentation_controller

    async def handleConnection(self, websocket: WebSocket) -> None:
        # 
        await websocket.accept()
        while True:
            try:
                request = await self.receiveTemplateRequest(websocket)
                await self.handleDashboardTemplateRequest(websocket, request)
            except WebSocketDisconnect:
                return

    async def receiveTemplateRequest(
        self,
        websocket: WebSocket,
    ) -> DashboardTemplateGetMessage:
        raw_message: object = await websocket.receive_json()
        if not isinstance(raw_message, dict):
            raise TypeError("An observability request must be a JSON object.")

        message_type = raw_message.get("type")
        if message_type != "dashboard_template.get":
            raise ValueError("The observability request type is invalid.")

        request_id = raw_message.get("request_id")
        if not isinstance(request_id, str):
            raise TypeError("The observability request_id must be a string.")

        return {
            "type": "dashboard_template.get",
            "request_id": request_id,
        }

    async def handleDashboardTemplateRequest(
        self,
        websocket: WebSocket,
        request: DashboardTemplateGetMessage,
    ) -> None:
        # 
        # TODO: related to component flow id(s) (ABReqId43, ABReqId106, ABReqId122): The controller propagates artifact-read exceptions and provides no structured read-failure code, so this endpoint cannot construct the required correlated failure response.
        response = self._validated_response_message(
            self._instrumentation_controller.get_dashboard_template(
                request["request_id"]
            )
        )
        if response["request_id"] != request["request_id"]:
            raise ValueError("The template response request_id does not match.")

        await self.sendDashboardTemplateResult(websocket, response)

    async def sendDashboardTemplateResult(
        self,
        websocket: WebSocket,
        message: DashboardTemplateResponseMessage,
    ) -> None:
        # 
        validated_message = self._validated_response_message(message)
        await websocket.send_json(validated_message)

    @staticmethod
    def _validated_response_message(
        message: object,
    ) -> DashboardTemplateResponseMessage:
        if not isinstance(message, dict):
            raise TypeError("A dashboard-template response must be a JSON object.")

        message_type = message.get("type")
        request_id = message.get("request_id")
        if not isinstance(request_id, str):
            raise TypeError("The dashboard-template response request_id must be a string.")

        if message_type == "dashboard_template.result":
            content = message.get("content")
            if not isinstance(content, str):
                raise TypeError("A dashboard-template result must contain string content.")
            return {
                "type": "dashboard_template.result",
                "request_id": request_id,
                "content": content,
            }

        if message_type == "dashboard_template.failure":
            code = message.get("code")
            if not isinstance(code, str):
                raise TypeError("A dashboard-template failure must contain a string code.")
            return {
                "type": "dashboard_template.failure",
                "request_id": request_id,
                "code": code,
            }

        raise ValueError("The dashboard-template response type is invalid.")


# 
