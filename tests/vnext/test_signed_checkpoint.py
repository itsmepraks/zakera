from datetime import datetime, timedelta, timezone

import pytest

from src.vnext.security.checkpoint import (
    CheckpointRollbackError,
    CheckpointVerificationError,
    SigningKeyRef,
    SystemCheckpointAuthority,
)
from src.vnext.security.integrity import IntegrityChain


PROJECT_ID = "33333333-3333-4333-8333-333333333333"
EVENT_1 = "77777777-7777-4777-8777-777777777777"
EVENT_2 = "88888888-8888-4888-8888-888888888888"
SIGNING_KEY = SigningKeyRef("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", 1)
NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)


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


def authority() -> SystemCheckpointAuthority:
    result = SystemCheckpointAuthority(FakeMacOsKeychain())
    result.provision_signing_key(SIGNING_KEY)
    return result


def heads():
    chain = IntegrityChain(PROJECT_ID, b"i" * 32)
    first = chain.append(b"one", EVENT_1, "run.started", NOW)
    second = chain.append(
        b"two",
        EVENT_2,
        "run.completed",
        NOW + timedelta(seconds=1),
        previous=first,
    )
    return chain.checkpoint(first), chain.checkpoint(second)


def test_signed_checkpoint_is_verified_and_anchored_outside_project_store() -> None:
    service = authority()
    _, latest = heads()
    signed = service.sign(latest, SIGNING_KEY)

    service.anchor(signed)
    loaded = service.load_anchor(PROJECT_ID)

    assert loaded == signed
    assert service.verify(loaded) == latest


def test_checkpoint_signature_detects_modified_head() -> None:
    service = authority()
    _, latest = heads()
    signed = service.sign(latest, SIGNING_KEY)
    tampered = signed.model_copy(update={"authenticator": "a" * 64})

    with pytest.raises(CheckpointVerificationError, match="signature is invalid"):
        service.verify(tampered)


def test_anchor_rejects_rollback_and_same_sequence_fork() -> None:
    service = authority()
    first, latest = heads()
    service.anchor(service.sign(latest, SIGNING_KEY))

    with pytest.raises(CheckpointRollbackError):
        service.anchor(service.sign(first, SIGNING_KEY))

    fork = latest.model_copy(update={"authenticator": "b" * 64})
    with pytest.raises(CheckpointRollbackError):
        service.anchor(service.sign(fork, SIGNING_KEY))


def test_anchor_write_is_idempotent() -> None:
    service = authority()
    _, latest = heads()
    signed = service.sign(latest, SIGNING_KEY)

    service.anchor(signed)
    service.anchor(signed)
