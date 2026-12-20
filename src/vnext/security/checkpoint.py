"""Owner-signed integrity checkpoints anchored outside mutable project storage."""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from threading import Lock
from typing import Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .canonical import canonical_json_bytes
from .envelope import OPAQUE_ID_PATTERN, _is_opaque_id
from .integrity import ChainHead
from .system_keyring import CredentialBackend, _validate_secure_backend


CHECKPOINT_VERSION = "zakera.signed-checkpoint/v1alpha1"
SIGNATURE_ALGORITHM = "Ed25519"
DEFAULT_CHECKPOINT_SERVICE = "org.zakera.vnext.integrity-checkpoints"
ED25519_PRIVATE_KEY_BYTES = 32
ED25519_SIGNATURE_BYTES = 64


class CheckpointSecurityError(Exception):
    """Base class for signing, verification, and anchor failures."""


class SigningKeyNotFound(CheckpointSecurityError):
    """Raised when an owner signing key is unavailable."""


class CheckpointVerificationError(CheckpointSecurityError):
    """Raised when a checkpoint signature is invalid."""


class CheckpointRollbackError(CheckpointSecurityError):
    """Raised when an anchor update would move history backward."""


@dataclass(frozen=True)
class SigningKeyRef:
    key_id: str
    key_version: int

    def __post_init__(self) -> None:
        if not _is_opaque_id(self.key_id):
            raise ValueError("signing key id must be a canonical UUIDv4 identifier")
        if self.key_version < 1:
            raise ValueError("signing key version must be positive")


class SignedChainCheckpoint(BaseModel):
    """Integrity-chain head signed by an owner key outside project storage."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    checkpoint_version: Literal["zakera.signed-checkpoint/v1alpha1"]
    chain_version: Literal["zakera.integrity-chain/v1alpha1"]
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    sequence: int = Field(ge=1)
    authenticator: str = Field(pattern=r"^[0-9a-f]{64}$")
    algorithm: Literal["Ed25519"]
    signing_key_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    signing_key_version: int = Field(ge=1)
    signature_b64: str = Field(min_length=88, max_length=88)

    @field_validator("signature_b64")
    @classmethod
    def validate_signature(cls, value: str) -> str:
        signature = _decode_b64(value)
        if len(signature) != ED25519_SIGNATURE_BYTES:
            raise ValueError("checkpoint signature has an invalid size")
        return value

    def chain_head(self) -> ChainHead:
        return ChainHead(
            chain_version=self.chain_version,
            project_id=self.project_id,
            sequence=self.sequence,
            authenticator=self.authenticator,
        )


class SystemCheckpointAuthority:
    """Keep signing keys and latest signed heads in a secure system backend."""

    def __init__(
        self,
        backend: CredentialBackend,
        service_name: str = DEFAULT_CHECKPOINT_SERVICE,
    ) -> None:
        _validate_secure_backend(backend)
        self._backend = backend
        self._service_name = service_name
        self._anchor_lock = Lock()

    @classmethod
    def from_system(
        cls,
        service_name: str = DEFAULT_CHECKPOINT_SERVICE,
    ) -> "SystemCheckpointAuthority":
        import keyring

        return cls(keyring.get_keyring(), service_name)

    def provision_signing_key(self, key_ref: SigningKeyRef) -> None:
        username = _signing_key_username(key_ref)
        try:
            if self._backend.get_password(self._service_name, username) is not None:
                raise CheckpointSecurityError("signing key reference already exists")
            private_key = Ed25519PrivateKey.generate()
            raw_key = private_key.private_bytes(
                serialization.Encoding.Raw,
                serialization.PrivateFormat.Raw,
                serialization.NoEncryption(),
            )
            self._backend.set_password(
                self._service_name,
                username,
                _encode_b64(raw_key),
            )
        except CheckpointSecurityError:
            raise
        except Exception as exc:
            raise CheckpointSecurityError("signing-key provisioning failed") from exc

    def sign(self, head: ChainHead, key_ref: SigningKeyRef) -> SignedChainCheckpoint:
        unsigned = _unsigned_checkpoint(head, key_ref)
        signature = self._load_private_key(key_ref).sign(canonical_json_bytes(unsigned))
        return SignedChainCheckpoint(
            **unsigned,
            signature_b64=_encode_b64(signature),
        )

    def verify(self, checkpoint: SignedChainCheckpoint) -> ChainHead:
        key_ref = SigningKeyRef(
            checkpoint.signing_key_id,
            checkpoint.signing_key_version,
        )
        try:
            self._load_private_key(key_ref).public_key().verify(
                _decode_b64(checkpoint.signature_b64),
                canonical_json_bytes(_unsigned_from_signed(checkpoint)),
            )
        except (InvalidSignature, ValueError) as exc:
            raise CheckpointVerificationError("checkpoint signature is invalid") from exc
        return checkpoint.chain_head()

    def anchor(self, checkpoint: SignedChainCheckpoint) -> None:
        self.verify(checkpoint)
        username = _anchor_username(checkpoint.project_id)
        with self._anchor_lock:
            try:
                current_json = self._backend.get_password(self._service_name, username)
                if current_json is not None:
                    try:
                        current = SignedChainCheckpoint.model_validate_json(current_json)
                    except ValueError as exc:
                        raise CheckpointVerificationError(
                            "trusted checkpoint anchor is invalid"
                        ) from exc
                    self.verify(current)
                    if current == checkpoint:
                        return
                    if checkpoint.sequence <= current.sequence:
                        raise CheckpointRollbackError(
                            "checkpoint anchor cannot move backward or fork at one sequence"
                        )
                self._backend.set_password(
                    self._service_name,
                    username,
                    checkpoint.model_dump_json(),
                )
            except CheckpointSecurityError:
                raise
            except Exception as exc:
                raise CheckpointSecurityError("checkpoint anchoring failed") from exc

    def load_anchor(self, project_id: str) -> SignedChainCheckpoint:
        if not _is_opaque_id(project_id):
            raise ValueError("project_id must be a canonical UUIDv4 identifier")
        try:
            value = self._backend.get_password(
                self._service_name,
                _anchor_username(project_id),
            )
            if value is None:
                raise CheckpointSecurityError("trusted checkpoint anchor was not found")
            checkpoint = SignedChainCheckpoint.model_validate_json(value)
            self.verify(checkpoint)
            if checkpoint.project_id != project_id:
                raise CheckpointVerificationError("checkpoint project does not match")
            return checkpoint
        except CheckpointSecurityError:
            raise
        except (ValueError, json.JSONDecodeError) as exc:
            raise CheckpointVerificationError("trusted checkpoint anchor is invalid") from exc
        except Exception as exc:
            raise CheckpointSecurityError("checkpoint retrieval failed") from exc

    def _load_private_key(self, key_ref: SigningKeyRef) -> Ed25519PrivateKey:
        try:
            encoded = self._backend.get_password(
                self._service_name,
                _signing_key_username(key_ref),
            )
        except Exception as exc:
            raise CheckpointSecurityError("signing-key retrieval failed") from exc
        if encoded is None:
            raise SigningKeyNotFound("signing key was not found")
        try:
            raw_key = _decode_b64(encoded)
            if len(raw_key) != ED25519_PRIVATE_KEY_BYTES:
                raise ValueError("invalid Ed25519 private key size")
            return Ed25519PrivateKey.from_private_bytes(raw_key)
        except ValueError as exc:
            raise CheckpointSecurityError("stored signing key is invalid") from exc


def _unsigned_checkpoint(head: ChainHead, key_ref: SigningKeyRef) -> dict:
    return {
        "checkpoint_version": CHECKPOINT_VERSION,
        "chain_version": head.chain_version,
        "project_id": head.project_id,
        "sequence": head.sequence,
        "authenticator": head.authenticator,
        "algorithm": SIGNATURE_ALGORITHM,
        "signing_key_id": key_ref.key_id,
        "signing_key_version": key_ref.key_version,
    }


def _unsigned_from_signed(checkpoint: SignedChainCheckpoint) -> dict:
    return checkpoint.model_dump(mode="json", exclude={"signature_b64"})


def _signing_key_username(key_ref: SigningKeyRef) -> str:
    return f"signing:{key_ref.key_id}:v{key_ref.key_version}"


def _anchor_username(project_id: str) -> str:
    return f"checkpoint:{project_id}"


def _encode_b64(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _decode_b64(value: str) -> bytes:
    try:
        decoded = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("checkpoint value must be canonical base64") from exc
    if _encode_b64(decoded) != value:
        raise ValueError("checkpoint value must be canonical base64")
    return decoded
