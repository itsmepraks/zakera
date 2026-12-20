"""Fail-closed root-key custody using an operating-system credential store."""

from __future__ import annotations

import base64
import binascii
import os
from typing import Optional, Protocol, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .envelope import AES_256_KEY_BYTES, GCM_NONCE_BYTES, KeyProvider, KeyRef


DEFAULT_KEYRING_SERVICE = "org.zakera.vnext.root-keys"
SECURE_BACKEND_MODULE_PREFIXES: Tuple[str, ...] = (
    "keyring.backends.macOS",
    "keyring.backends.Windows",
    "keyring.backends.SecretService",
    "keyring.backends.kwallet",
)


class RootKeyCustodyError(Exception):
    """Base class for failures at the operating-system key boundary."""


class InsecureKeyringBackend(RootKeyCustodyError):
    """Raised when the active credential backend is not explicitly trusted."""


class RootKeyNotFound(RootKeyCustodyError):
    """Raised when a referenced root key is not available."""


class RootKeyAlreadyExists(RootKeyCustodyError):
    """Raised rather than replacing existing root key material."""


class CredentialBackend(Protocol):
    priority: float

    def get_password(self, service: str, username: str) -> Optional[str]:
        """Return the stored credential or None."""

    def set_password(self, service: str, username: str, password: str) -> None:
        """Store a credential in the operating-system facility."""

    def delete_password(self, service: str, username: str) -> None:
        """Delete a credential from the operating-system facility."""


class SystemKeyringKeyProvider(KeyProvider):
    """Keep root AES keys in a verified operating-system credential backend."""

    def __init__(
        self,
        backend: CredentialBackend,
        service_name: str = DEFAULT_KEYRING_SERVICE,
    ) -> None:
        _validate_secure_backend(backend)
        if not service_name or len(service_name) > 255:
            raise ValueError("keyring service name has an invalid size")
        self._backend = backend
        self._service_name = service_name

    @classmethod
    def from_system(cls, service_name: str = DEFAULT_KEYRING_SERVICE) -> "SystemKeyringKeyProvider":
        import keyring

        return cls(keyring.get_keyring(), service_name)

    def provision_root_key(self, key_ref: KeyRef) -> None:
        username = _key_username(key_ref)
        try:
            existing = self._backend.get_password(self._service_name, username)
            if existing is not None:
                raise RootKeyAlreadyExists("root key reference already exists")
            key = AESGCM.generate_key(bit_length=256)
            self._backend.set_password(
                self._service_name,
                username,
                base64.b64encode(key).decode("ascii"),
            )
        except RootKeyAlreadyExists:
            raise
        except Exception as exc:
            raise RootKeyCustodyError("operating-system key provisioning failed") from exc

    def load_aead_key(self, key_ref: KeyRef) -> bytes:
        try:
            encoded = self._backend.get_password(
                self._service_name,
                _key_username(key_ref),
            )
        except Exception as exc:
            raise RootKeyCustodyError("operating-system key retrieval failed") from exc
        if encoded is None:
            raise RootKeyNotFound("root key reference was not found")
        try:
            key = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise RootKeyCustodyError("stored root key is invalid") from exc
        if len(key) != AES_256_KEY_BYTES or base64.b64encode(key).decode("ascii") != encoded:
            raise RootKeyCustodyError("stored root key is invalid")
        return key

    def reserve_nonce(self, key_ref: KeyRef) -> bytes:
        self.load_aead_key(key_ref)
        return os.urandom(GCM_NONCE_BYTES)

    def retire_root_key(self, key_ref: KeyRef) -> None:
        self.load_aead_key(key_ref)
        try:
            self._backend.delete_password(
                self._service_name,
                _key_username(key_ref),
            )
        except Exception as exc:
            raise RootKeyCustodyError("operating-system key retirement failed") from exc


def _validate_secure_backend(backend: CredentialBackend) -> None:
    module = type(backend).__module__
    priority = getattr(backend, "priority", 0)
    if priority <= 0 or not module.startswith(SECURE_BACKEND_MODULE_PREFIXES):
        raise InsecureKeyringBackend(
            "Zakera requires a directly selected operating-system credential backend"
        )


def _key_username(key_ref: KeyRef) -> str:
    return f"{key_ref.key_id}:v{key_ref.key_version}"
