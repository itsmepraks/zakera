"""Short-lived owner sessions for the local vNext control plane."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Callable, Dict, Optional
from uuid import uuid4

from .envelope import OPAQUE_ID_PATTERN


DEFAULT_SESSION_TTL = timedelta(minutes=15)
SESSION_TOKEN_BYTES = 32
CSRF_TOKEN_BYTES = 32


class SessionAuthenticationError(Exception):
    """Raised when a session is absent, expired, revoked, or invalid."""


@dataclass(frozen=True)
class OwnerSessionCredentials:
    """Bearer and CSRF secrets returned once after owner authentication."""

    session_id: str
    session_token: str = field(repr=False)
    csrf_token: str = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True)
class OwnerSessionRecord:
    """Server-side session state that never stores bearer tokens in plaintext."""

    session_id: str
    owner_scope_id: str
    session_token_hash: bytes = field(repr=False)
    csrf_token_hash: bytes = field(repr=False)
    issued_at: datetime
    expires_at: datetime


class InMemoryOwnerSessionStore:
    """Thread-safe, process-local session store for the local-first MVP."""

    def __init__(self) -> None:
        self._records: Dict[bytes, OwnerSessionRecord] = {}
        self._lock = Lock()

    def put(self, record: OwnerSessionRecord) -> None:
        with self._lock:
            self._records[record.session_token_hash] = record

    def get(self, session_token_hash: bytes) -> Optional[OwnerSessionRecord]:
        with self._lock:
            return self._records.get(session_token_hash)

    def delete(self, session_token_hash: bytes) -> bool:
        with self._lock:
            return self._records.pop(session_token_hash, None) is not None


class OwnerSessionManager:
    """Issue sessions only after a separate owner-authentication boundary succeeds."""

    def __init__(
        self,
        store: InMemoryOwnerSessionStore,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        ttl: timedelta = DEFAULT_SESSION_TTL,
    ) -> None:
        if ttl <= timedelta(0) or ttl > timedelta(hours=24):
            raise ValueError("session ttl must be greater than zero and at most 24 hours")
        self._store = store
        self._clock = clock
        self._ttl = ttl

    def issue_after_owner_authentication(self, owner_scope_id: str) -> OwnerSessionCredentials:
        if not _is_opaque_id(owner_scope_id):
            raise ValueError("owner_scope_id must be a canonical UUIDv4 identifier")
        issued_at = self._now()
        expires_at = issued_at + self._ttl
        session_token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
        csrf_token = secrets.token_urlsafe(CSRF_TOKEN_BYTES)
        record = OwnerSessionRecord(
            session_id=str(uuid4()),
            owner_scope_id=owner_scope_id,
            session_token_hash=_token_hash(b"session", session_token),
            csrf_token_hash=_token_hash(b"csrf", csrf_token),
            issued_at=issued_at,
            expires_at=expires_at,
        )
        self._store.put(record)
        return OwnerSessionCredentials(
            session_id=record.session_id,
            session_token=session_token,
            csrf_token=csrf_token,
            expires_at=expires_at,
        )

    def authenticate(
        self,
        session_token: str,
        csrf_token: Optional[str] = None,
        require_csrf: bool = False,
    ) -> str:
        token_hash = _token_hash(b"session", session_token)
        record = self._store.get(token_hash)
        if record is None:
            raise SessionAuthenticationError("owner session is invalid")
        if self._now() >= record.expires_at:
            self._store.delete(token_hash)
            raise SessionAuthenticationError("owner session is invalid")
        if require_csrf:
            if csrf_token is None or not hmac.compare_digest(
                record.csrf_token_hash,
                _token_hash(b"csrf", csrf_token),
            ):
                raise SessionAuthenticationError("owner session is invalid")
        return record.owner_scope_id

    def revoke(self, session_token: str) -> None:
        self._store.delete(_token_hash(b"session", session_token))

    def rotate(self, session_token: str, csrf_token: str) -> OwnerSessionCredentials:
        owner_scope_id = self.authenticate(
            session_token,
            csrf_token,
            require_csrf=True,
        )
        self.revoke(session_token)
        return self.issue_after_owner_authentication(owner_scope_id)

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("session clock must return a timezone-aware datetime")
        return value


def _token_hash(domain: bytes, token: str) -> bytes:
    if not isinstance(token, str) or not token or len(token) > 256:
        return hashlib.sha256(domain + b"\x00invalid").digest()
    return hashlib.sha256(domain + b"\x00" + token.encode("utf-8")).digest()


def _is_opaque_id(value: str) -> bool:
    return re.fullmatch(OPAQUE_ID_PATTERN, value) is not None
