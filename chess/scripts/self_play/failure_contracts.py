from typing import Literal, NotRequired, Protocol, TypedDict

from .failure_classification import FailureClass as _FailureClass


RuntimeFailure = TypedDict(
    "RuntimeFailure",
    {
        "class": _FailureClass,
        "operation": str,
        "message": str,
        "correlationId": NotRequired[str],
    },
)


class _FailureHandlingContext(TypedDict, total=False):
    correlationId: str


class FailureHandlingContract(Protocol):
    def propagate(self, failure: RuntimeFailure) -> None: ...

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: _FailureHandlingContext,
    ) -> None: ...

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["retry_by_user", "degrade", "preserve_state", "fail_operation"]: ...
