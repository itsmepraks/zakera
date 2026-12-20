"""Passphrase-protected portable export envelopes."""

from __future__ import annotations

import base64
import binascii
import os
from typing import Literal
from uuid import uuid4

from argon2.low_level import ARGON2_VERSION, Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .canonical import canonical_json_bytes
from .envelope import GCM_NONCE_BYTES, GCM_TAG_BYTES, OPAQUE_ID_PATTERN


EXPORT_VERSION = "zakera.passphrase-export/v1alpha1"
EXPORT_ALGORITHM = "AES-256-GCM"
EXPORT_KDF = "Argon2id"
EXPORT_SALT_BYTES = 16
EXPORT_KEY_BYTES = 32
EXPORT_TIME_COST = 3
EXPORT_MEMORY_COST_KIB = 64 * 1024
EXPORT_PARALLELISM = 4
MAX_EXPORT_PLAINTEXT_BYTES = 64 * 1024 * 1024
MAX_EXPORT_CIPHERTEXT_BYTES = MAX_EXPORT_PLAINTEXT_BYTES + GCM_TAG_BYTES
MAX_EXPORT_CIPHERTEXT_B64_CHARS = ((MAX_EXPORT_CIPHERTEXT_BYTES + 2) // 3) * 4
MAX_PASSPHRASE_BYTES = 1024


class ExportProtectionError(Exception):
    """Base class for portable export protection failures."""


class InvalidExportPassphrase(ExportProtectionError):
    """Raised when a passphrase is empty or exceeds the bounded input size."""


class ExportAuthenticationError(ExportProtectionError):
    """Raised when an export cannot be authenticated and decrypted."""


class ExportTooLarge(ExportProtectionError):
    """Raised when an export exceeds the bounded in-memory format."""


class PassphraseExport(BaseModel):
    """Serializable ciphertext with a fixed, reviewable Argon2id profile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    export_version: Literal["zakera.passphrase-export/v1alpha1"]
    export_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    algorithm: Literal["AES-256-GCM"]
    kdf: Literal["Argon2id"]
    argon2_version: Literal[19]
    time_cost: Literal[3]
    memory_cost_kib: Literal[65536]
    parallelism: Literal[4]
    salt_b64: str = Field(min_length=24, max_length=24)
    nonce_b64: str = Field(min_length=16, max_length=16)
    ciphertext_b64: str = Field(
        min_length=24,
        max_length=MAX_EXPORT_CIPHERTEXT_B64_CHARS,
    )

    @field_validator("salt_b64")
    @classmethod
    def validate_salt(cls, value: str) -> str:
        if len(_decode_b64(value, "salt")) != EXPORT_SALT_BYTES:
            raise ValueError("export salt has an invalid size")
        return value

    @field_validator("nonce_b64")
    @classmethod
    def validate_nonce(cls, value: str) -> str:
        if len(_decode_b64(value, "nonce")) != GCM_NONCE_BYTES:
            raise ValueError("export nonce has an invalid size")
        return value

    @field_validator("ciphertext_b64")
    @classmethod
    def validate_ciphertext(cls, value: str) -> str:
        ciphertext = _decode_b64(value, "ciphertext")
        if len(ciphertext) < GCM_TAG_BYTES:
            raise ValueError("export ciphertext is too short")
        if len(ciphertext) > MAX_EXPORT_CIPHERTEXT_BYTES:
            raise ValueError("export ciphertext exceeds the supported size")
        return value


class PassphraseExportProtector:
    """Encrypt and authenticate one portable payload with Argon2id and AES-GCM."""

    def protect(self, plaintext: bytes, passphrase: str) -> PassphraseExport:
        if len(plaintext) > MAX_EXPORT_PLAINTEXT_BYTES:
            raise ExportTooLarge("portable export exceeds the supported size")
        passphrase_bytes = _passphrase_bytes(passphrase)
        export_id = str(uuid4())
        salt = os.urandom(EXPORT_SALT_BYTES)
        nonce = os.urandom(GCM_NONCE_BYTES)
        header = _header(export_id, salt)
        key = _derive_key(passphrase_bytes, salt)
        ciphertext = AESGCM(key).encrypt(nonce, plaintext, canonical_json_bytes(header))
        return PassphraseExport(
            **header,
            nonce_b64=_encode_b64(nonce),
            ciphertext_b64=_encode_b64(ciphertext),
        )

    def unprotect(self, envelope: PassphraseExport, passphrase: str) -> bytes:
        passphrase_bytes = _passphrase_bytes(passphrase)
        salt = _decode_b64(envelope.salt_b64, "salt")
        nonce = _decode_b64(envelope.nonce_b64, "nonce")
        ciphertext = _decode_b64(envelope.ciphertext_b64, "ciphertext")
        key = _derive_key(passphrase_bytes, salt)
        try:
            return AESGCM(key).decrypt(
                nonce,
                ciphertext,
                canonical_json_bytes(_header(envelope.export_id, salt)),
            )
        except (InvalidTag, ValueError) as exc:
            raise ExportAuthenticationError("portable export authentication failed") from exc


def _header(export_id: str, salt: bytes) -> dict:
    return {
        "export_version": EXPORT_VERSION,
        "export_id": export_id,
        "algorithm": EXPORT_ALGORITHM,
        "kdf": EXPORT_KDF,
        "argon2_version": ARGON2_VERSION,
        "time_cost": EXPORT_TIME_COST,
        "memory_cost_kib": EXPORT_MEMORY_COST_KIB,
        "parallelism": EXPORT_PARALLELISM,
        "salt_b64": _encode_b64(salt),
    }


def _derive_key(passphrase: bytes, salt: bytes) -> bytes:
    return hash_secret_raw(
        secret=passphrase,
        salt=salt,
        time_cost=EXPORT_TIME_COST,
        memory_cost=EXPORT_MEMORY_COST_KIB,
        parallelism=EXPORT_PARALLELISM,
        hash_len=EXPORT_KEY_BYTES,
        type=Type.ID,
        version=ARGON2_VERSION,
    )


def _passphrase_bytes(passphrase: str) -> bytes:
    if not isinstance(passphrase, str):
        raise InvalidExportPassphrase("portable export passphrase must be text")
    encoded = passphrase.encode("utf-8")
    if not encoded or len(encoded) > MAX_PASSPHRASE_BYTES:
        raise InvalidExportPassphrase("portable export passphrase has an invalid size")
    return encoded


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
