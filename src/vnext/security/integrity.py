"""Tamper-evident project event and receipt chains."""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Literal, Optional, Sequence

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .canonical import canonical_json_bytes
from .envelope import OPAQUE_ID_PATTERN, TYPE_VERSION_PATTERN


INTEGRITY_CHAIN_VERSION = "zakera.integrity-chain/v1alpha1"
GENESIS_AUTHENTICATOR = "0" * 64
SHA256_PATTERN = r"^[0-9a-f]{64}$"
INTEGRITY_KEY_BYTES = 32


class IntegrityVerificationError(Exception):
    """Raised when an authenticated chain is incomplete or has been changed."""


class IntegrityEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chain_version: Literal["zakera.integrity-chain/v1alpha1"]
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    sequence: int = Field(ge=1)
    event_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    event_type: str = Field(pattern=TYPE_VERSION_PATTERN)
    occurred_at: AwareDatetime
    previous_authenticator: str = Field(pattern=SHA256_PATTERN)
    payload_sha256: str = Field(pattern=SHA256_PATTERN)
    authenticator: str = Field(pattern=SHA256_PATTERN)


class ChainHead(BaseModel):
    """Checkpoint that must be authenticated outside the mutable event store."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    chain_version: Literal["zakera.integrity-chain/v1alpha1"]
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    sequence: int = Field(ge=1)
    authenticator: str = Field(pattern=SHA256_PATTERN)


class IntegrityChain:
    """Create and verify an HMAC-SHA-256 chain with an independent key."""

    def __init__(self, project_id: str, integrity_key: bytes) -> None:
        if re.fullmatch(OPAQUE_ID_PATTERN, project_id) is None:
            raise ValueError("project_id must be a canonical UUIDv4 identifier")
        if not isinstance(integrity_key, bytes) or len(integrity_key) != INTEGRITY_KEY_BYTES:
            raise ValueError("integrity keys must contain 32 bytes")
        self._project_id = project_id
        self._integrity_key = integrity_key

    def append(
        self,
        payload: bytes,
        event_id: str,
        event_type: str,
        occurred_at: AwareDatetime,
        previous: Optional[IntegrityEntry] = None,
    ) -> IntegrityEntry:
        if previous is None:
            sequence = 1
            previous_authenticator = GENESIS_AUTHENTICATOR
        else:
            if previous.project_id != self._project_id:
                raise IntegrityVerificationError("previous entry belongs to another project")
            sequence = previous.sequence + 1
            previous_authenticator = previous.authenticator
        payload_sha256 = hashlib.sha256(payload).hexdigest()
        unsigned = _unsigned_entry(
            project_id=self._project_id,
            sequence=sequence,
            event_id=event_id,
            event_type=event_type,
            occurred_at=occurred_at,
            previous_authenticator=previous_authenticator,
            payload_sha256=payload_sha256,
        )
        authenticator = hmac.new(
            self._integrity_key,
            canonical_json_bytes(unsigned),
            hashlib.sha256,
        ).hexdigest()
        return IntegrityEntry(authenticator=authenticator, **unsigned)

    @staticmethod
    def checkpoint(entry: IntegrityEntry) -> ChainHead:
        """Create a head that a separate signing or trusted-storage layer must anchor."""

        return ChainHead(
            chain_version=entry.chain_version,
            project_id=entry.project_id,
            sequence=entry.sequence,
            authenticator=entry.authenticator,
        )

    def verify(
        self,
        entries: Sequence[IntegrityEntry],
        payloads: Sequence[bytes],
        expected_head: ChainHead,
    ) -> None:
        if len(entries) != len(payloads):
            raise IntegrityVerificationError("entry and payload counts differ")
        if not entries:
            raise IntegrityVerificationError("integrity chain is empty")
        if expected_head.chain_version != INTEGRITY_CHAIN_VERSION:
            raise IntegrityVerificationError("trusted chain head version is unsupported")
        if expected_head.project_id != self._project_id:
            raise IntegrityVerificationError("trusted chain head belongs to another project")
        previous_authenticator = GENESIS_AUTHENTICATOR
        for expected_sequence, (entry, payload) in enumerate(
            zip(entries, payloads), start=1
        ):
            if entry.project_id != self._project_id:
                raise IntegrityVerificationError("entry belongs to another project")
            if entry.sequence != expected_sequence:
                raise IntegrityVerificationError("integrity sequence is not contiguous")
            if not hmac.compare_digest(
                entry.previous_authenticator,
                previous_authenticator,
            ):
                raise IntegrityVerificationError("previous authenticator does not match")
            payload_sha256 = hashlib.sha256(payload).hexdigest()
            if not hmac.compare_digest(entry.payload_sha256, payload_sha256):
                raise IntegrityVerificationError("payload digest does not match")
            unsigned = _unsigned_entry(
                project_id=entry.project_id,
                sequence=entry.sequence,
                event_id=entry.event_id,
                event_type=entry.event_type,
                occurred_at=entry.occurred_at,
                previous_authenticator=entry.previous_authenticator,
                payload_sha256=entry.payload_sha256,
            )
            expected = hmac.new(
                self._integrity_key,
                canonical_json_bytes(unsigned),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(entry.authenticator, expected):
                raise IntegrityVerificationError("entry authenticator does not match")
            previous_authenticator = entry.authenticator
        if expected_head.sequence != entries[-1].sequence or not hmac.compare_digest(
            expected_head.authenticator,
            entries[-1].authenticator,
        ):
            raise IntegrityVerificationError("integrity chain does not reach trusted head")


def _unsigned_entry(
    *,
    project_id: str,
    sequence: int,
    event_id: str,
    event_type: str,
    occurred_at: AwareDatetime,
    previous_authenticator: str,
    payload_sha256: str,
) -> dict:
    return {
        "chain_version": INTEGRITY_CHAIN_VERSION,
        "project_id": project_id,
        "sequence": sequence,
        "event_id": event_id,
        "event_type": event_type,
        "occurred_at": occurred_at.isoformat(),
        "previous_authenticator": previous_authenticator,
        "payload_sha256": payload_sha256,
    }

