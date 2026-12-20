import pytest

from src.vnext.security.envelope import KeyRef
from src.vnext.security.system_keyring import (
    InsecureKeyringBackend,
    RootKeyAlreadyExists,
    RootKeyNotFound,
    SystemKeyringKeyProvider,
)


KEY_REF = KeyRef("11111111-1111-4111-8111-111111111111", 1)


class FakeMacOsKeychain:
    __module__ = "keyring.backends.macOS"
    priority = 5

    def __init__(self) -> None:
        self.values = {}

    def get_password(self, service: str, username: str):
        return self.values.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.values[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        del self.values[(service, username)]


class FakePlaintextBackend(FakeMacOsKeychain):
    __module__ = "keyring.backends.chainer"


def test_root_key_is_provisioned_loaded_and_retired_without_plaintext_repr() -> None:
    backend = FakeMacOsKeychain()
    provider = SystemKeyringKeyProvider(backend)

    provider.provision_root_key(KEY_REF)
    key = provider.load_aead_key(KEY_REF)

    assert len(key) == 32
    assert key.hex() not in repr(provider)
    provider.retire_root_key(KEY_REF)
    with pytest.raises(RootKeyNotFound):
        provider.load_aead_key(KEY_REF)


def test_existing_root_key_is_never_overwritten() -> None:
    provider = SystemKeyringKeyProvider(FakeMacOsKeychain())
    provider.provision_root_key(KEY_REF)
    first = provider.load_aead_key(KEY_REF)

    with pytest.raises(RootKeyAlreadyExists):
        provider.provision_root_key(KEY_REF)

    assert provider.load_aead_key(KEY_REF) == first


def test_unknown_or_chained_backend_is_rejected() -> None:
    with pytest.raises(InsecureKeyringBackend):
        SystemKeyringKeyProvider(FakePlaintextBackend())


def test_nonce_generation_requires_an_existing_key() -> None:
    provider = SystemKeyringKeyProvider(FakeMacOsKeychain())

    with pytest.raises(RootKeyNotFound):
        provider.reserve_nonce(KEY_REF)
