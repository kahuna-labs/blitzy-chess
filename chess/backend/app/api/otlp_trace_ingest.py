from fastapi import Request, Response
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
    ExportTraceServiceResponse,
)
from opentelemetry.proto.trace.v1.trace_pb2 import Span

from backend.app.observability.trace_buffer import ObservabilityTraceBuffer


__all__ = ["LocalOtlpTraceIngestRoute"]


class LocalOtlpTraceIngestRoute:
    """Receive OTLP protobuf batches and delegate accepted spans to the buffer."""

    def __init__(self, trace_buffer: ObservabilityTraceBuffer) -> None:
        self._trace_buffer = trace_buffer

    async def ingest(self, request: Request) -> Response:
        # 
        if request.headers.get("content-type") != "application/x-protobuf":
            return Response(status_code=415)

        body = await request.body()
        export_request = ExportTraceServiceRequest()
        try:
            export_request.ParseFromString(body)
        except DecodeError:
            return Response(status_code=400)

        spans: tuple[Span, ...] = tuple(
            span
            for resource_spans in export_request.resource_spans
            for scope_spans in resource_spans.scope_spans
            for span in scope_spans.spans
        )

        try:
            self._trace_buffer.append_spans(spans)
        except Exception:
            return Response(status_code=500)

        response = ExportTraceServiceResponse()
        return Response(
            content=response.SerializeToString(),
            status_code=200,
            media_type="application/x-protobuf",
        )


# 
