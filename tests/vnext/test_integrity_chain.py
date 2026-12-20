from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.vnext.security.integrity import IntegrityChain, IntegrityVerificationError


PROJECT_ID = "33333333-3333-4333-8333-333333333333"
OTHER_PROJECT_ID = "66666666-6666-4666-8666-666666666666"
EVENT_1 = "77777777-7777-4777-8777-777777777777"
EVENT_2 = "88888888-8888-4888-8888-888888888888"
NOW = datetime(2026, 12, 19, 20, 0, tzinfo=timezone.utc)


def chain_entries():
    chain = IntegrityChain(PROJECT_ID, AESGCM.generate_key(bit_length=256))
    first_payload = b"encrypted-event-one"
    second_payload = b"encrypted-event-two"
    first = chain.append(first_payload, EVENT_1, "run.started", NOW)
    second = chain.append(
        second_payload,
        EVENT_2,
        "run.completed",
        NOW + timedelta(seconds=1),
        previous=first,
    )
    return chain, [first, second], [first_payload, second_payload]


def test_integrity_chain_verifies_complete_history() -> None:
    chain, entries, payloads = chain_entries()

    chain.verify(entries, payloads, chain.checkpoint(entries[-1]))


def test_modified_payload_is_detected() -> None:
    chain, entries, payloads = chain_entries()
    payloads[0] = b"modified"

    with pytest.raises(IntegrityVerificationError, match="payload digest"):
        chain.verify(entries, payloads, chain.checkpoint(entries[-1]))


def test_deleted_or_reordered_entry_is_detected() -> None:
    chain, entries, payloads = chain_entries()

    expected_head = chain.checkpoint(entries[-1])
    with pytest.raises(IntegrityVerificationError, match="trusted head"):
        chain.verify(entries[:1], payloads[:1], expected_head)
    with pytest.raises(IntegrityVerificationError):
        chain.verify(list(reversed(entries)), list(reversed(payloads)), expected_head)


def test_modified_authenticator_is_detected() -> None:
    chain, entries, payloads = chain_entries()
    entries[0] = entries[0].model_copy(update={"authenticator": "a" * 64})

    with pytest.raises(IntegrityVerificationError, match="entry authenticator"):
        chain.verify(entries, payloads, chain.checkpoint(entries[-1]))


def test_wrong_integrity_key_is_detected() -> None:
    chain, entries, payloads = chain_entries()
    other = IntegrityChain(PROJECT_ID, AESGCM.generate_key(bit_length=256))

    with pytest.raises(IntegrityVerificationError, match="entry authenticator"):
        other.verify(entries, payloads, chain.checkpoint(entries[-1]))


def test_cross_project_chain_is_rejected() -> None:
    chain, entries, payloads = chain_entries()
    other = IntegrityChain(OTHER_PROJECT_ID, AESGCM.generate_key(bit_length=256))

    with pytest.raises(IntegrityVerificationError, match="another project"):
        other.verify(entries, payloads, chain.checkpoint(entries[-1]))


def test_integrity_key_must_be_independent_256_bit_material() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        IntegrityChain(PROJECT_ID, b"short")

