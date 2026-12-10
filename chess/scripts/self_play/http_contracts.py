from typing import Literal, Never, TypeAlias, TypedDict


class _EmptyParams(TypedDict):
    pass


_RequestHeaders = TypedDict(
    "_RequestHeaders",
    {"X-Request-ID": str},
    total=False,
)

_ResponseHeaders = TypedDict(
    "_ResponseHeaders",
    {"X-Request-ID": str},
)


class _ReadyResponseBody(TypedDict):
    status: Literal["ready"]


class _UnavailableResponseBody(TypedDict):
    status: Literal["pending", "failed"]


class _ReadyResponse(TypedDict):
    statusCode: Literal[200]
    body: _ReadyResponseBody


class _UnavailableResponse(TypedDict):
    statusCode: Literal[503]
    body: _UnavailableResponseBody


ReadinessResponseValidation: TypeAlias = _ReadyResponse | _UnavailableResponse


class GET_api_ready(TypedDict):
    method: Literal["GET"]
    path: Literal["/api/ready"]
    pathParams: _EmptyParams
    queryParams: _EmptyParams
    requestHeaders: _RequestHeaders
    requestBody: Never
    responseHeaders: _ResponseHeaders
    responses: ReadinessResponseValidation


class CorrelationHeaderValidation(TypedDict):
    requestHeader: _RequestHeaders
    responseHeader: _ResponseHeaders
