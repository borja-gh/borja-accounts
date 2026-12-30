from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, field_validator

from application.agent_errors import AgentAPIError
from domain.exceptions import DomainError
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository

from .agent_api import Permission


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    grants: dict[str, list[Permission]] = Field(min_length=1)
    expires_at: datetime

    @field_validator("expires_at")
    @classmethod
    def expiry_timezone(cls, value):
        if value.tzinfo is None:
            raise ValueError("La caducidad debe incluir zona horaria.")
        return value.astimezone(timezone.utc)


class GrantsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    grants: dict[str, list[Permission]] = Field(min_length=1)


def local_owner(request: Request):
    host = request.url.hostname
    if host not in {"localhost", "127.0.0.1", "::1"}:
        raise AgentAPIError(403, "local_owner_required", "La gestión de tokens solo está disponible en el host local.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if origin is not None:
            if origin != f"{request.url.scheme}://{request.url.netloc}":
                raise AgentAPIError(403, "local_origin_required", "El origen debe coincidir con la aplicación local.")
        if request.headers.get("sec-fetch-site") not in {None, "same-origin", "none"}:
            raise AgentAPIError(403, "local_origin_required", "Abre la gestión desde la aplicación local.")


class AgentAdminRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request):
            try:
                return await handler(request)
            except AgentAPIError as exc:
                return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status,
                                    headers={"Cache-Control": "no-store"})
            except DomainError as exc:
                return JSONResponse({"error": {"code": "business_rule", "message": str(exc)}}, exc.status_code)
            except RequestValidationError:
                return JSONResponse({"error": {"code": "validation_error", "message": "Revisa nombre, cuentas, permisos y caducidad."}}, 422)
        return route


def create_agent_admin_router(repository):
    router = APIRouter(prefix="/api/agent-tokens", tags=["Local owner — agent tokens"],
                       dependencies=[Depends(local_owner)], route_class=AgentAdminRoute)
    tokens = AgentTokenRepository(repository)

    @router.get("")
    def list_tokens(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {"tokens": tokens.list()}

    @router.post("", status_code=201)
    def issue_token(body: TokenRequest, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return tokens.issue(body.name, body.grants, body.expires_at)

    @router.post("/{token_id}/revoke", status_code=204)
    def revoke_token(token_id: UUID):
        tokens.revoke(str(token_id))
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.put("/{token_id}")
    def update_token_grants(token_id: UUID, body: GrantsRequest, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return tokens.update_grants(str(token_id), body.grants)

    @router.post("/{token_id}/rotate", status_code=200)
    def rotate_token(token_id: UUID, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return tokens.rotate(str(token_id))

    return router
