from types import MappingProxyType
from typing import Mapping
from uuid import uuid4



class HttpCorrelationContextFactory:
    def createHeaders(self) -> Mapping[str, str]:
        """Create an opaque request ID for the outbound request.

        No existing-ID propagation source is declared, so each call creates a
        fresh identifier and returns it as a read-only request-header mapping.
        """
        # 
        return MappingProxyType({"X-Request-ID": str(uuid4())})
