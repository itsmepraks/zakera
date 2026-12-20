"""Authenticated owner API for the first encrypted vNext project record."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import FastAPI, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ..contracts.project_bundle import ProjectBundle
from ..security.canonical import canonical_json_bytes
from ..security.envelope import OPAQUE_ID_PATTERN, KeyRef, RecordContext
from ..security.session import OwnerSessionManager, SessionAuthenticationError
from ..storage.encrypted_sqlite import (
    EncryptedRecordCorrupt,
    EncryptedRecordNotFound,
    EncryptedSqliteRecordStore,
)
from ..storage.wrapped_keys import SqliteWrappedKeyRepository, WrappedKeyNotFound


PROJECT_BUNDLE_SCHEMA = "zakera.project-bundle/v1alpha1"
MAX_REQUEST_BODY_BYTES = 16 * 1024 * 1024


class RequestBodyTooLarge(Exception):
    """Raised while streaming a request beyond the vNext API limit."""


class RequestBodyLimitMiddleware:
    """Bound request bytes before FastAPI parses protected JSON."""

    def __init__(self, app, max_bytes: int = MAX_REQUEST_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    await _send_too_large(scope, receive, send)
                    return
            except ValueError:
                await _send_too_large(scope, receive, send)
                return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise RequestBodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except RequestBodyTooLarge:
            await _send_too_large(scope, receive, send)


@dataclass(frozen=True)
class VNextApiServices:
    sessions: OwnerSessionManager
    records: EncryptedSqliteRecordStore
    keys: SqliteWrappedKeyRepository


def create_vnext_app(services: VNextApiServices) -> FastAPI:
    """Create an isolated app with no legacy routes, middleware, or startup side effects."""

    app = FastAPI(
        title="Zakera vNext owner API",
        version="0.1.0-alpha",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(RequestBodyLimitMiddleware)

    @app.middleware("http")
    async def owner_session_boundary(request: Request, call_next):
        try:
            owner_scope_id = _authenticate(
                services.sessions,
                request.headers.get("authorization"),
                csrf_token=request.headers.get("x-csrf-token"),
                require_csrf=request.method not in {"GET", "HEAD", "OPTIONS"},
            )
        except HTTPException:
            return JSONResponse(status_code=401, content={"detail": "owner session is invalid"})
        request.state.owner_scope_id = owner_scope_id
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": "request validation failed"})

    @app.get("/vnext/status")
    async def status() -> dict:
        return {"status": "pre-alpha", "execution_enabled": False}

    @app.put("/vnext/projects/{project_id}/bundles/{record_id}", status_code=204)
    async def put_bundle(
        bundle: ProjectBundle,
        request: Request,
        project_id: str = Path(pattern=OPAQUE_ID_PATTERN),
        record_id: str = Path(pattern=OPAQUE_ID_PATTERN),
    ) -> None:
        owner_scope_id = request.state.owner_scope_id
        try:
            wrapped = services.keys.get_active(owner_scope_id, project_id)
        except WrappedKeyNotFound as exc:
            raise HTTPException(status_code=409, detail="project key is unavailable") from exc
        context = _bundle_context(owner_scope_id, project_id, record_id)
        key_ref = KeyRef(wrapped.encryption_key_id, wrapped.key_version)
        services.records.put(
            canonical_json_bytes(bundle.model_dump(mode="json")),
            context,
            key_ref,
        )

    @app.get("/vnext/projects/{project_id}/bundles/{record_id}")
    async def get_bundle(
        request: Request,
        project_id: str = Path(pattern=OPAQUE_ID_PATTERN),
        record_id: str = Path(pattern=OPAQUE_ID_PATTERN),
    ) -> ProjectBundle:
        owner_scope_id = request.state.owner_scope_id
        try:
            plaintext = services.records.get(
                _bundle_context(owner_scope_id, project_id, record_id)
            )
            return ProjectBundle.model_validate_json(plaintext)
        except EncryptedRecordNotFound as exc:
            raise HTTPException(status_code=404, detail="project bundle was not found") from exc
        except (EncryptedRecordCorrupt, ValueError) as exc:
            raise HTTPException(status_code=503, detail="project bundle is unavailable") from exc

    return app


def _authenticate(
    sessions: OwnerSessionManager,
    authorization: Optional[str],
    csrf_token: Optional[str] = None,
    require_csrf: bool = False,
) -> str:
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="owner session is invalid")
    token = authorization.removeprefix("Bearer ")
    try:
        return sessions.authenticate(token, csrf_token, require_csrf=require_csrf)
    except SessionAuthenticationError as exc:
        raise HTTPException(status_code=401, detail="owner session is invalid") from exc


def _bundle_context(owner_scope_id: str, project_id: str, record_id: str) -> RecordContext:
    return RecordContext(
        owner_scope_id=owner_scope_id,
        project_id=project_id,
        record_type="project_bundle",
        record_id=record_id,
        schema_version=PROJECT_BUNDLE_SCHEMA,
    )


async def _send_too_large(scope, receive, send) -> None:
    response = JSONResponse(
        status_code=413,
        content={"detail": "request body exceeds the size limit"},
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )
    await response(scope, receive, send)
