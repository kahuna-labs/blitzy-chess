from collections import deque
from collections.abc import Sequence

from opentelemetry.proto.trace.v1.trace_pb2 import Span


_TRACE_BUFFER_CAPACITY = 2_048


class ObservabilityTraceBuffer:
    """Retain a bounded, process-local window of accepted trace spans."""

    def __init__(self) -> None:
        self._spans: deque[Span] = deque(maxlen=_TRACE_BUFFER_CAPACITY)

    def append_spans(self, spans: Sequence[Span]) -> None:
        #  Keep the latest spans; the deque evicts the oldest when full.
        self._spans.extend(spans)
