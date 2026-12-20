"""Wrapped project-key hierarchy for Zakera vNext."""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass, field
from typing import Literal
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .canonical import canonical_json_bytes
from .envelope import (
    AES_256_KEY_BYTES,
    OPAQUE_ID_PATTERN,
    AesGcmRecordCipher,
    EncryptedRecord,
    KeyRef,
    RecordContext,
)


KEY_SET_SCHEMA_VERSION = "zakera.project-key-set/v1alpha1"


class KeyHierarchyError(Exception):
    """Raised when wrapped project-key metadata is invalid or inconsistent."""


@dataclass(frozen=True)
class ProjectKeyMaterial:
    """Unwrapped project keys with secret bytes hidden from representation."""

    project_id: str
    key_version: int
    encryption_ref: KeyRef
    encryption_key: bytes = field(repr=False)
    integrity_key_id: str
    integrity_key: bytes = field(repr=False)


class KeySetModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WrappedProjectKeySet(KeySetModel):
    schema_version: Literal["zakera.project-key-set/v1alpha1"]
    owner_scope_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    key_set_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    key_version: int = Field(ge=1)
    encryption_key_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    integrity_key_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    envelope: EncryptedRecord


class _ProjectKeyPayload(KeySetModel):
    schema_version: Literal["zakera.project-key-set/v1alpha1"]
    owner_scope_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    key_set_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    key_version: int = Field(ge=1)
    encryption_key_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    encryption_key_b64: str = Field(min_length=44, max_length=44)
    integrity_key_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    integrity_key_b64: str = Field(min_length=44, max_length=44)

    @field_validator("encryption_key_b64", "integrity_key_b64")
    @classmethod
    def validate_key(cls, value: str) -> str:
        key = _decode_key(value)
        if len(key) != AES_256_KEY_BYTES:
            raise ValueError("project keys must contain 32 bytes")
        return value


class ProjectKeyHierarchy:
    """Generate independent project keys and wrap them under a root cipher."""

    def __init__(self, root_cipher: AesGcmRecordCipher) -> None:
        self._root_cipher = root_cipher

    def create(
        self,
        owner_scope_id: str,
        project_id: str,
        key_version: int,
        root_key_ref: KeyRef,
    ) -> tuple[WrappedProjectKeySet, ProjectKeyMaterial]:
        if key_version < 1:
            raise ValueError("key_version must be positive")
        key_set_id = str(uuid4())
        encryption_key_id = str(uuid4())
        integrity_key_id = str(uuid4())
        encryption_key = AESGCM.generate_key(bit_length=256)
        integrity_key = AESGCM.generate_key(bit_length=256)
        payload = _ProjectKeyPayload(
            schema_version=KEY_SET_SCHEMA_VERSION,
            owner_scope_id=owner_scope_id,
            project_id=project_id,
            key_set_id=key_set_id,
            key_version=key_version,
            encryption_key_id=encryption_key_id,
            encryption_key_b64=_encode_key(encryption_key),
            integrity_key_id=integrity_key_id,
            integrity_key_b64=_encode_key(integrity_key),
        )
        context = _key_set_context(owner_scope_id, project_id, key_set_id)
        envelope = self._root_cipher.encrypt(
            canonical_json_bytes(payload.model_dump(mode="json")),
            context,
            root_key_ref,
        )
        wrapped = WrappedProjectKeySet(
            schema_version=KEY_SET_SCHEMA_VERSION,
            owner_scope_id=owner_scope_id,
            project_id=project_id,
            key_set_id=key_set_id,
            key_version=key_version,
            encryption_key_id=encryption_key_id,
            integrity_key_id=integrity_key_id,
            envelope=envelope,
        )
        material = _material_from_payload(payload)
        return wrapped, material

    def unwrap(self, wrapped: WrappedProjectKeySet) -> ProjectKeyMaterial:
        context = _key_set_context(
            wrapped.owner_scope_id,
            wrapped.project_id,
            wrapped.key_set_id,
        )
        plaintext = self._root_cipher.decrypt(wrapped.envelope, context)
        try:
            payload = _ProjectKeyPayload.model_validate_json(plaintext)
        except ValueError as exc:
            raise KeyHierarchyError("wrapped project-key payload is invalid") from exc
        expected = (
            wrapped.schema_version,
            wrapped.owner_scope_id,
            wrapped.project_id,
            wrapped.key_set_id,
            wrapped.key_version,
            wrapped.encryption_key_id,
            wrapped.integrity_key_id,
        )
        actual = (
            payload.schema_version,
            payload.owner_scope_id,
            payload.project_id,
            payload.key_set_id,
            payload.key_version,
            payload.encryption_key_id,
            payload.integrity_key_id,
        )
        if actual != expected:
            raise KeyHierarchyError("wrapped project-key metadata does not match")
        return _material_from_payload(payload)


def _key_set_context(owner_scope_id: str, project_id: str, key_set_id: str) -> RecordContext:
    return RecordContext(
        owner_scope_id=owner_scope_id,
        project_id=project_id,
        record_type="project_key_set",
        record_id=key_set_id,
        schema_version=KEY_SET_SCHEMA_VERSION,
    )


def _material_from_payload(payload: _ProjectKeyPayload) -> ProjectKeyMaterial:
    return ProjectKeyMaterial(
        project_id=payload.project_id,
        key_version=payload.key_version,
        encryption_ref=KeyRef(payload.encryption_key_id, payload.key_version),
        encryption_key=_decode_key(payload.encryption_key_b64),
        integrity_key_id=payload.integrity_key_id,
        integrity_key=_decode_key(payload.integrity_key_b64),
    )


def _encode_key(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _decode_key(value: str) -> bytes:
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("project key must be canonical base64") from exc
    if _encode_key(decoded) != value:
        raise ValueError("project key must be canonical base64")
    return decoded

