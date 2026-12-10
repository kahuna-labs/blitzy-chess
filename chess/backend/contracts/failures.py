from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict


FailureClass = Literal[
    "external_input",
    "configuration",
    "resource_initialization",
    "worker",
    "transport",
    "artifact_io",
    "timeout",
]


@dataclass(frozen=True, slots=True)
class RuntimeFailure:
    # `class` is a Python keyword; `failure_class` represents that contract field.
    failure_class: FailureClass
    operation: str
    message: str
    correlationId: str | None = None


class _FailureLogContext(TypedDict, total=False):
    correlationId: str


class FailureHandlingContract(Protocol):
    def propagate(self, failure: RuntimeFailure) -> None: ...

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: _FailureLogContext,
    ) -> None: ...

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["retry_by_user", "degrade", "preserve_state", "fail_operation"]: ...
