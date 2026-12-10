from __future__ import annotations

from typing import Literal

import structlog

from backend.contracts.failures import (
    FailureHandlingContract,
    RuntimeFailure,
    _FailureLogContext,
)


__all__ = ["RuntimeFailureHandler"]


class RuntimeFailureHandler(FailureHandlingContract):
    """Logs structured runtime failures and preserves fail-operation policy."""

    def __init__(self) -> None:
        self._logger = structlog.get_logger(__name__)

    def propagate(self, failure: RuntimeFailure) -> None:
        raise RuntimeError(f"{failure.operation}: {failure.message}")

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: _FailureLogContext,
    ) -> None:
        self._logger.error(
            "backend.runtime_failure",
            failure_class=failure.failure_class,
            operation=failure.operation,
            message=failure.message,
            **context,
        )

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["retry_by_user", "degrade", "preserve_state", "fail_operation"]:
        _ = failure
        return "fail_operation"
