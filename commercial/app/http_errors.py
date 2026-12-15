from typing import Annotated
from uuid import UUID

from fastapi import Header
from fastapi.responses import JSONResponse

from .core.errors import Failure

Key = Annotated[UUID, Header(alias="Idempotency-Key", description=(
    "UUID par action. Réutiliser la même clé et les mêmes données lors des nouvelles tentatives "
    "pendant 24 h. Une clé réutilisée avec une autre demande renvoie 409."))]


_CODES = {"conflict": 409, "missing": 404, "payment": 402, "invalid": 422,
          "forbidden": 403, "large": 413, "limited": 429, "unavailable": 503,
          "preview": 503, "provider": 502}


def failure_response(request, error: Failure):
    headers = {}
    if error.retry_after:
        headers["Retry-After"] = str(error.retry_after)
    if error.kind == "preview":
        headers["Idempotency-Status"] = "failed"
    return JSONResponse({"detail": str(error)}, _CODES[error.kind], headers=headers)
