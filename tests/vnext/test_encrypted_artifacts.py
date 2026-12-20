from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.vnext.security.envelope import AesGcmRecordCipher, KeyRef
from src.vnext.security.testing import InMemoryKeyProvider
from src.vnext.storage.encrypted_artifacts import (
    EncryptedArtifactCorrupt,
    EncryptedArtifactNotFound,
    EncryptedArtifactRotationError,
    EncryptedArtifactStore,
)


OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
ARTIFACT_ID = "77777777-7777-4777-8777-777777777777"
KEY_REF = KeyRef("44444444-4444-4444-8444-444444444444", 1)
NEW_KEY_REF = KeyRef("55555555-5555-4555-8555-555555555555", 2)
CONTENT = b"private artifact content that must never reach disk"


def store(root: Path) -> EncryptedArtifactStore:
    provider = InMemoryKeyProvider()
    provider.add_key(KEY_REF, AESGCM.generate_key(bit_length=256))
    return EncryptedArtifactStore(root, AesGcmRecordCipher(provider))


def rotatable_store(root: Path) -> EncryptedArtifactStore:
    provider = InMemoryKeyProvider()
    provider.add_key(KEY_REF, AESGCM.generate_key(bit_length=256))
    provider.add_key(NEW_KEY_REF, AESGCM.generate_key(bit_length=256))
    return EncryptedArtifactStore(root, AesGcmRecordCipher(provider))


def test_artifact_round_trips_and_durable_files_contain_no_plaintext(tmp_path: Path) -> None:
    artifacts = store(tmp_path / "artifacts")

    artifacts.put(OWNER_ID, PROJECT_ID, ARTIFACT_ID, CONTENT, KEY_REF)

    assert artifacts.get(OWNER_ID, PROJECT_ID, ARTIFACT_ID) == CONTENT
    durable = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert CONTENT not in durable
    assert b"private artifact" not in durable


def test_artifact_tampering_fails_closed(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    artifacts = store(root)
    artifacts.put(OWNER_ID, PROJECT_ID, ARTIFACT_ID, CONTENT, KEY_REF)
    target = next(root.rglob("*.zakera"))
    changed = bytearray(target.read_bytes())
    changed[-10] ^= 1
    target.write_bytes(changed)

    with pytest.raises(EncryptedArtifactCorrupt):
        artifacts.get(OWNER_ID, PROJECT_ID, ARTIFACT_ID)


def test_artifact_delete_and_missing_read_fail_closed(tmp_path: Path) -> None:
    artifacts = store(tmp_path / "artifacts")
    artifacts.put(OWNER_ID, PROJECT_ID, ARTIFACT_ID, CONTENT, KEY_REF)

    assert artifacts.delete(OWNER_ID, PROJECT_ID, ARTIFACT_ID) is True
    assert artifacts.delete(OWNER_ID, PROJECT_ID, ARTIFACT_ID) is False
    with pytest.raises(EncryptedArtifactNotFound):
        artifacts.get(OWNER_ID, PROJECT_ID, ARTIFACT_ID)


def test_artifact_rotation_stages_all_files_before_publish(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    artifacts = rotatable_store(root)
    second_id = "88888888-8888-4888-8888-888888888888"
    artifacts.put(OWNER_ID, PROJECT_ID, ARTIFACT_ID, b"one", KEY_REF)
    artifacts.put(OWNER_ID, PROJECT_ID, second_id, b"two", KEY_REF)

    assert artifacts.rotate_project(OWNER_ID, PROJECT_ID, NEW_KEY_REF) == 2

    assert artifacts.get(OWNER_ID, PROJECT_ID, ARTIFACT_ID) == b"one"
    assert artifacts.get(OWNER_ID, PROJECT_ID, second_id) == b"two"


def test_failed_artifact_rotation_publishes_no_partial_changes(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    artifacts = rotatable_store(root)
    second_id = "88888888-8888-4888-8888-888888888888"
    artifacts.put(OWNER_ID, PROJECT_ID, ARTIFACT_ID, b"one", KEY_REF)
    artifacts.put(OWNER_ID, PROJECT_ID, second_id, b"two", KEY_REF)
    paths = sorted(root.rglob("*.zakera"))
    before = {path: path.read_bytes() for path in paths}
    paths[-1].write_bytes(b"invalid")
    before[paths[-1]] = b"invalid"

    with pytest.raises(EncryptedArtifactRotationError):
        artifacts.rotate_project(OWNER_ID, PROJECT_ID, NEW_KEY_REF)

    assert {path: path.read_bytes() for path in paths} == before
    assert not list(root.rglob("*.rotate"))
