import base64

import pytest
from pydantic import ValidationError

from src.vnext.security.export import (
    ExportAuthenticationError,
    InvalidExportPassphrase,
    MAX_EXPORT_CIPHERTEXT_B64_CHARS,
    PassphraseExport,
    PassphraseExportProtector,
)


PAYLOAD = b'{"project":{"title":"private export","goal":"recover safely"}}'
PASSPHRASE = "correct horse battery staple"


def test_passphrase_export_round_trips_without_plaintext() -> None:
    protector = PassphraseExportProtector()

    envelope = protector.protect(PAYLOAD, PASSPHRASE)
    serialized = envelope.model_dump_json()

    assert protector.unprotect(envelope, PASSPHRASE) == PAYLOAD
    assert "private export" not in serialized
    assert "recover safely" not in serialized


def test_wrong_passphrase_fails_without_partial_plaintext() -> None:
    protector = PassphraseExportProtector()
    envelope = protector.protect(PAYLOAD, PASSPHRASE)

    with pytest.raises(ExportAuthenticationError, match="authentication failed"):
        protector.unprotect(envelope, "incorrect passphrase")


def test_header_tampering_fails_closed() -> None:
    protector = PassphraseExportProtector()
    envelope = protector.protect(PAYLOAD, PASSPHRASE)
    changed_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    tampered = envelope.model_copy(update={"export_id": changed_id})

    with pytest.raises(ExportAuthenticationError):
        protector.unprotect(tampered, PASSPHRASE)


def test_ciphertext_tampering_fails_closed() -> None:
    protector = PassphraseExportProtector()
    envelope = protector.protect(PAYLOAD, PASSPHRASE)
    ciphertext = bytearray(base64.b64decode(envelope.ciphertext_b64))
    ciphertext[0] ^= 1
    tampered = envelope.model_copy(
        update={"ciphertext_b64": base64.b64encode(ciphertext).decode("ascii")}
    )

    with pytest.raises(ExportAuthenticationError):
        protector.unprotect(tampered, PASSPHRASE)


def test_empty_passphrase_is_rejected() -> None:
    with pytest.raises(InvalidExportPassphrase):
        PassphraseExportProtector().protect(PAYLOAD, "")


def test_unbounded_kdf_parameters_are_not_accepted() -> None:
    envelope = PassphraseExportProtector().protect(PAYLOAD, PASSPHRASE)
    data = envelope.model_dump(mode="json")
    data["memory_cost_kib"] = 2**31

    with pytest.raises(ValidationError):
        PassphraseExport.model_validate(data)


def test_encoded_ciphertext_is_bounded_before_field_validation() -> None:
    schema = PassphraseExport.model_json_schema()

    assert (
        schema["properties"]["ciphertext_b64"]["maxLength"]
        == MAX_EXPORT_CIPHERTEXT_B64_CHARS
    )
