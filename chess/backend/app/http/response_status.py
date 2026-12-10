from fastapi import Response


class FastAPIResponseStatusAdapter:
    def emitSelectedStatus(self, response: Response, status_code: int) -> Response:
        # 
        response.status_code = status_code
        return response
