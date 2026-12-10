from typing import Literal, TypeAlias


FailureClass: TypeAlias = Literal[
    "external_input",
    "configuration",
    "resource_initialization",
    "worker",
    "transport",
    "artifact_io",
    "timeout",
]
