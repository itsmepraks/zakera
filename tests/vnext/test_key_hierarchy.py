import base64

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.vnext.security.envelope import AesGcmRecordCipher, KeyRef, RecordContextMismatch
from src.vnext.security.keys import KeyHierarchyError, ProjectKeyHierarchy
from src.vnext.security.testing import InMemoryKeyProvider


OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
OTHER_PROJECT_ID = "66666666-6666-4666-8666-666666666666"
ROOT_KEY_REF = KeyRef("11111111-1111-4111-8111-111111111111", 1)


def hierarchy() -> ProjectKeyHierarchy:
    provider = InMemoryKeyProvider()
    provider.add_key(ROOT_KEY_REF, AESGCM.generate_key(bit_length=256))
    return ProjectKeyHierarchy(AesGcmRecordCipher(provider))


def test_project_keys_are_independent_and_round_trip() -> None:
    service = hierarchy()

    wrapped, created = service.create(OWNER_ID, PROJECT_ID, 1, ROOT_KEY_REF)
    unwrapped = service.unwrap(wrapped)

    assert unwrapped == created
    assert created.encryption_key != created.integrity_key
    assert created.encryption_ref.key_id != created.integrity_key_id


def test_wrapped_record_does_not_serialize_project_keys() -> None:
    service = hierarchy()
    wrapped, material = service.create(OWNER_ID, PROJECT_ID, 1, ROOT_KEY_REF)

    serialized = wrapped.model_dump_json()

    assert base64.b64encode(material.encryption_key).decode("ascii") not in serialized
    assert base64.b64encode(material.integrity_key).decode("ascii") not in serialized


def test_wrapped_keys_cannot_move_to_another_project() -> None:
    service = hierarchy()
    wrapped, _ = service.create(OWNER_ID, PROJECT_ID, 1, ROOT_KEY_REF)
    substituted = wrapped.model_copy(update={"project_id": OTHER_PROJECT_ID})

    with pytest.raises(RecordContextMismatch):
        service.unwrap(substituted)


def test_cleartext_key_metadata_must_match_authenticated_payload() -> None:
    service = hierarchy()
    wrapped, _ = service.create(OWNER_ID, PROJECT_ID, 1, ROOT_KEY_REF)
    substituted = wrapped.model_copy(update={"key_version": 2})

    with pytest.raises(KeyHierarchyError, match="metadata does not match"):
        service.unwrap(substituted)


def test_rotation_generates_new_independent_keys() -> None:
    service = hierarchy()
    first, first_material = service.create(OWNER_ID, PROJECT_ID, 1, ROOT_KEY_REF)
    second, second_material = service.create(OWNER_ID, PROJECT_ID, 2, ROOT_KEY_REF)

    assert first.key_set_id != second.key_set_id
    assert first_material.encryption_key != second_material.encryption_key
    assert first_material.integrity_key != second_material.integrity_key
    assert second_material.key_version == 2

