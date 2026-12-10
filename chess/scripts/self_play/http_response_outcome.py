from dataclasses import dataclass
from typing import Protocol, TypeAlias, Union


class _HttpResponse(Protocol):
    @property
    def status_code(self) -> int: ...


@dataclass(frozen=True, slots=True)
class HttpResponseStatusOutcomeEnvelope:
    status_code: int


TransportFailureOutcome: TypeAlias = Exception


class HttpResponseOutcomeInterpreter:
    def classify(
        self,
        outcome: Union[_HttpResponse, Exception],
    ) -> Union[HttpResponseStatusOutcomeEnvelope, TransportFailureOutcome]:
        # 
        if isinstance(outcome, Exception):
            return outcome

        return HttpResponseStatusOutcomeEnvelope(status_code=outcome.status_code)
