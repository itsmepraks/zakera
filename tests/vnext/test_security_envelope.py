import base64
from typing import Optional

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import ValidationError

from src.vnext.security.envelope import (
    AesGcmRecordCipher,
    EncryptedRecord,
    InvalidKeyMaterial,
    InvalidNonce,
    KeyRef,
    NonceReuseError,
    RecordContext,
    RecordContextMismatch,
    RecordDecryptionError,
    RecordTooLarge,
    MAX_RECORD_PLAINTEXT_BYTES,
)
from src.vnext.security.testing import InMemoryKeyProvider


KEY_REF = KeyRef(key_id="11111111-1111-4111-8111-111111111111", key_version=1)
CONTEXT = RecordContext(
    owner_scope_id="22222222-2222-4222-8222-222222222222",
    project_id="33333333-3333-4333-8333-333333333333",
    record_type="project_bundle",
    record_id="44444444-4444-4444-8444-444444444444",
    schema_version="zakera.project-bundle/v1alpha1",
)
PLAINTEXT = b'{"goal":"private owner project"}'


def cipher_with_key(
    key: Optional[bytes] = None, nonce_source=None
) -> tuple[AesGcmRecordCipher, InMemoryKeyProvider]:
    provider = InMemoryKeyProvider(nonce_source=nonce_source)
    provider.add_key(KEY_REF, key or AESGCM.generate_key(bit_length=256))
    return AesGcmRecordCipher(provider), provider


def test_round_trip_does_not_serialize_plaintext() -> None:
    cipher, _ = cipher_with_key()

    envelope = cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)
    serialized = envelope.model_dump_json()

    assert cipher.decrypt(envelope, CONTEXT) == PLAINTEXT
    assert "private owner project" not in serialized
    assert envelope.algorithm == "AES-256-GCM"


def test_tampered_ciphertext_fails_closed() -> None:
    cipher, _ = cipher_with_key()
    envelope = cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)
    ciphertext = bytearray(base64.b64decode(envelope.ciphertext_b64))
    ciphertext[0] ^= 1
    tampered = envelope.model_copy(
        update={"ciphertext_b64": base64.b64encode(ciphertext).decode("ascii")}
    )

    with pytest.raises(RecordDecryptionError, match="authentication failed"):
        cipher.decrypt(tampered, CONTEXT)


def test_wrong_key_fails_closed() -> None:
    cipher, provider = cipher_with_key()
    envelope = cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)
    provider.add_key(KEY_REF, AESGCM.generate_key(bit_length=256))

    with pytest.raises(RecordDecryptionError, match="authentication failed"):
        cipher.decrypt(envelope, CONTEXT)


def test_record_substitution_is_rejected_before_decryption() -> None:
    cipher, _ = cipher_with_key()
    envelope = cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)
    other_context = CONTEXT.model_copy(
        update={"record_id": "55555555-5555-4555-8555-555555555555"}
    )

    with pytest.raises(RecordContextMismatch, match="context does not match"):
        cipher.decrypt(envelope, other_context)


def test_context_tampering_breaks_authentication() -> None:
    cipher, _ = cipher_with_key()
    envelope = cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)
    tampered = envelope.model_copy(
        update={"context": CONTEXT.model_copy(update={"record_type": "memory"})}
    )

    with pytest.raises(RecordDecryptionError, match="authentication failed"):
        cipher.decrypt(tampered, tampered.context)


def test_nonce_reuse_is_a_blocking_failure() -> None:
    nonce = b"n" * 12
    cipher, _ = cipher_with_key(nonce_source=lambda: nonce)
    cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)

    with pytest.raises(NonceReuseError, match="reuse a nonce"):
        cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)


def test_invalid_nonce_length_is_rejected() -> None:
    cipher, _ = cipher_with_key(nonce_source=lambda: b"short")

    with pytest.raises(InvalidNonce, match="12 bytes"):
        cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)


def test_non_aes_256_key_is_rejected() -> None:
    cipher, _ = cipher_with_key(key=b"k" * 16)

    with pytest.raises(InvalidKeyMaterial, match="32 bytes"):
        cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF)


def test_oversized_record_is_rejected_before_encryption() -> None:
    cipher, _ = cipher_with_key()

    with pytest.raises(RecordTooLarge, match="size limit"):
        cipher.encrypt(b"x" * (MAX_RECORD_PLAINTEXT_BYTES + 1), CONTEXT, KEY_REF)


def test_context_requires_opaque_unencrypted_identifiers() -> None:
    data = CONTEXT.model_dump(mode="json")
    data["project_id"] = "My private project title"

    with pytest.raises(ValidationError):
        RecordContext.model_validate(data)


def test_context_rejects_non_v4_uuid_identifiers() -> None:
    data = CONTEXT.model_dump(mode="json")
    data["record_id"] = "44444444-4444-1444-8444-444444444444"

    with pytest.raises(ValidationError):
        RecordContext.model_validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("envelope_version", "unknown"),
        ("algorithm", "AES-CBC"),
        ("nonce_b64", base64.b64encode(b"short").decode("ascii")),
        ("ciphertext_b64", "not base64"),
    ],
)
def test_unknown_or_malformed_envelope_fields_are_rejected(field: str, value: str) -> None:
    cipher, _ = cipher_with_key()
    data = cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF).model_dump(mode="json")
    data[field] = value

    with pytest.raises(ValidationError):
        EncryptedRecord.model_validate(data)


def test_envelope_rejects_runtime_specific_fields() -> None:
    cipher, _ = cipher_with_key()
    data = cipher.encrypt(PLAINTEXT, CONTEXT, KEY_REF).model_dump(mode="json")
    data["provider_payload"] = {"secret": "value"}

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        EncryptedRecord.model_validate(data)
