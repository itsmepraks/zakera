"""Authenticated record encryption for Zakera vNext.

This module owns ciphertext construction only. Production root-key custody and
wrapped project-key persistence belong behind ``KeyProvider`` implementations.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
from dataclasses import dataclass
from threading import Lock
from typing import Literal, Protocol, Set, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field, field_validator


ENVELOPE_VERSION = "zakera.encrypted-record/v1alpha1"
ALGORITHM = "AES-256-GCM"
AES_256_KEY_BYTES = 32
GCM_NONCE_BYTES = 12
GCM_TAG_BYTES = 16
MAX_RECORD_PLAINTEXT_BYTES = 16 * 1024 * 1024
MAX_CIPHERTEXT_BYTES = MAX_RECORD_PLAINTEXT_BYTES + GCM_TAG_BYTES
MAX_CIPHERTEXT_B64_CHARS = ((MAX_CIPHERTEXT_BYTES + 2) // 3) * 4
OPAQUE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"
TYPE_VERSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$"


class SecurityEnvelopeError(Exception):
    """Base class for failures that must not release plaintext."""


class InvalidKeyMaterial(SecurityEnvelopeError):
    """Raised when a key provider returns an unusable key."""


class InvalidNonce(SecurityEnvelopeError):
    """Raised when a key provider returns an unusable nonce."""


class NonceReuseError(SecurityEnvelopeError):
    """Raised when a nonce repeats for a key in this cipher instance."""


class RecordContextMismatch(SecurityEnvelopeError):
    """Raised before decryption when a record is presented in another context."""


class RecordDecryptionError(SecurityEnvelopeError):
    """Raised when ciphertext authentication fails without leaking why."""


class RecordTooLarge(SecurityEnvelopeError):
    """Raised before encryption or decryption allocates an unsupported record."""


@dataclass(frozen=True)
class KeyRef:
    """Opaque reference to a versioned project encryption key."""

    key_id: str
    key_version: int

    def __post_init__(self) -> None:
        if not _is_opaque_id(self.key_id):
            raise ValueError("key_id must be an opaque identifier")
        if self.key_version < 1:
            raise ValueError("key_version must be positive")


class KeyProvider(Protocol):
    """Narrow boundary implemented by an external production key provider."""

    def load_aead_key(self, key_ref: KeyRef) -> bytes:
        """Return one unwrapped project key to the trusted cipher service."""

    def reserve_nonce(self, key_ref: KeyRef) -> bytes:
        """Atomically reserve a fresh nonce for the referenced key version."""


class EnvelopeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RecordContext(EnvelopeModel):
    """Authenticated routing metadata that prevents record substitution."""

    owner_scope_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    record_type: str = Field(pattern=TYPE_VERSION_PATTERN)
    record_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    schema_version: str = Field(pattern=TYPE_VERSION_PATTERN)


class EncryptedRecord(EnvelopeModel):
    """Serializable authenticated ciphertext plus minimal routing metadata."""

    envelope_version: Literal["zakera.encrypted-record/v1alpha1"]
    algorithm: Literal["AES-256-GCM"]
    key_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    key_version: int = Field(ge=1)
    context: RecordContext
    nonce_b64: str = Field(min_length=16, max_length=16)
    ciphertext_b64: str = Field(min_length=24, max_length=MAX_CIPHERTEXT_B64_CHARS)

    @field_validator("nonce_b64")
    @classmethod
    def validate_nonce(cls, value: str) -> str:
        decoded = _decode_b64(value, "nonce")
        if len(decoded) != GCM_NONCE_BYTES:
            raise ValueError(f"nonce must decode to {GCM_NONCE_BYTES} bytes")
        return value

    @field_validator("ciphertext_b64")
    @classmethod
    def validate_ciphertext(cls, value: str) -> str:
        decoded = _decode_b64(value, "ciphertext")
        if len(decoded) < GCM_TAG_BYTES:
            raise ValueError("ciphertext is too short to contain an authentication tag")
        return value


class AesGcmRecordCipher:
    """Encrypt and authenticate records with versioned project keys."""

    def __init__(self, key_provider: KeyProvider) -> None:
        self._key_provider = key_provider
        self._used_nonces: Set[Tuple[str, int, bytes]] = set()
        self._nonce_lock = Lock()

    def encrypt(self, plaintext: bytes, context: RecordContext, key_ref: KeyRef) -> EncryptedRecord:
        if len(plaintext) > MAX_RECORD_PLAINTEXT_BYTES:
            raise RecordTooLarge("record exceeds the authenticated-envelope size limit")
        key = self._load_key(key_ref)
        nonce = self._key_provider.reserve_nonce(key_ref)
        self._validate_and_record_nonce(key_ref, nonce)
        aad = _associated_data(context, key_ref)
        ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
        return EncryptedRecord(
            envelope_version=ENVELOPE_VERSION,
            algorithm=ALGORITHM,
            key_id=key_ref.key_id,
            key_version=key_ref.key_version,
            context=context,
            nonce_b64=_encode_b64(nonce),
            ciphertext_b64=_encode_b64(ciphertext),
        )

    def decrypt(self, envelope: EncryptedRecord, expected_context: RecordContext) -> bytes:
        if envelope.envelope_version != ENVELOPE_VERSION or envelope.algorithm != ALGORITHM:
            raise RecordDecryptionError("unsupported encrypted record envelope")
        key_ref = KeyRef(key_id=envelope.key_id, key_version=envelope.key_version)
        if not hmac.compare_digest(
            _canonical_json(envelope.context.model_dump(mode="json")),
            _canonical_json(expected_context.model_dump(mode="json")),
        ):
            raise RecordContextMismatch("encrypted record context does not match")

        key = self._load_key(key_ref)
        nonce = _decode_b64(envelope.nonce_b64, "nonce")
        ciphertext = _decode_b64(envelope.ciphertext_b64, "ciphertext")
        if len(ciphertext) > MAX_CIPHERTEXT_BYTES:
            raise RecordTooLarge("record exceeds the authenticated-envelope size limit")
        aad = _associated_data(expected_context, key_ref)
        try:
            return AESGCM(key).decrypt(nonce, ciphertext, aad)
        except (InvalidTag, ValueError) as exc:
            raise RecordDecryptionError("record authentication failed") from exc

    def _load_key(self, key_ref: KeyRef) -> bytes:
        key = self._key_provider.load_aead_key(key_ref)
        if not isinstance(key, bytes) or len(key) != AES_256_KEY_BYTES:
            raise InvalidKeyMaterial(f"AES-256-GCM keys must contain {AES_256_KEY_BYTES} bytes")
        return key

    def _validate_and_record_nonce(self, key_ref: KeyRef, nonce: bytes) -> None:
        if not isinstance(nonce, bytes) or len(nonce) != GCM_NONCE_BYTES:
            raise InvalidNonce(f"AES-GCM nonces must contain {GCM_NONCE_BYTES} bytes")
        identity = (key_ref.key_id, key_ref.key_version, nonce)
        with self._nonce_lock:
            if identity in self._used_nonces:
                raise NonceReuseError("key provider attempted to reuse a nonce")
            self._used_nonces.add(identity)


def _associated_data(context: RecordContext, key_ref: KeyRef) -> bytes:
    return _canonical_json(
        {
            "algorithm": ALGORITHM,
            "context": context.model_dump(mode="json"),
            "envelope_version": ENVELOPE_VERSION,
            "key_id": key_ref.key_id,
            "key_version": key_ref.key_version,
        }
    )


def _canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _encode_b64(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _decode_b64(value: str, label: str) -> bytes:
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"{label} must be canonical base64") from exc
    if _encode_b64(decoded) != value:
        raise ValueError(f"{label} must be canonical base64")
    return decoded


def _is_opaque_id(value: str) -> bool:
    if not 1 <= len(value) <= 128:
        return False
    first, *rest = value
    return first.isascii() and first.isalnum() and all(
        character.isascii() and (character.isalnum() or character in "._:-")
        for character in rest
    )

