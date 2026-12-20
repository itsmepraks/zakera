from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.vnext.security.envelope import AesGcmRecordCipher, KeyRef, RecordContext
from src.vnext.security.keys import ProjectKeyHierarchy
from src.vnext.security.testing import InMemoryKeyProvider
from src.vnext.storage.encrypted_artifacts import (
    EncryptedArtifactNotFound,
    EncryptedArtifactStore,
)
from src.vnext.storage.encrypted_sqlite import (
    EncryptedRecordNotFound,
    EncryptedSqliteRecordStore,
)
from src.vnext.storage.lifecycle import ProjectCryptoLifecycle
from src.vnext.storage.wrapped_keys import (
    SqliteWrappedKeyRepository,
    WrappedKeyNotFound,
    WrappedProjectKeyProvider,
)


OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
RECORD_ID = "77777777-7777-4777-8777-777777777777"
ARTIFACT_ID = "88888888-8888-4888-8888-888888888888"
ROOT_REF = KeyRef("11111111-1111-4111-8111-111111111111", 1)


def setup_lifecycle(tmp_path: Path):
    root_provider = InMemoryKeyProvider()
    root_provider.add_key(ROOT_REF, AESGCM.generate_key(bit_length=256))
    hierarchy = ProjectKeyHierarchy(AesGcmRecordCipher(root_provider))
    keys = SqliteWrappedKeyRepository(tmp_path / "keys.db")
    first, first_material = hierarchy.create(OWNER_ID, PROJECT_ID, 1, ROOT_REF)
    second, second_material = hierarchy.create(OWNER_ID, PROJECT_ID, 2, ROOT_REF)
    keys.add(first, activate=True)
    keys.add(second)
    provider = WrappedProjectKeyProvider(keys, hierarchy)
    cipher = AesGcmRecordCipher(provider)
    records = EncryptedSqliteRecordStore(tmp_path / "records.db", cipher)
    artifacts = EncryptedArtifactStore(tmp_path / "artifacts", cipher)
    lifecycle = ProjectCryptoLifecycle(records, artifacts, keys)
    return lifecycle, records, artifacts, keys, first_material, second_material


def record_context() -> RecordContext:
    return RecordContext(
        owner_scope_id=OWNER_ID,
        project_id=PROJECT_ID,
        record_type="project_bundle",
        record_id=RECORD_ID,
        schema_version="zakera.project-bundle/v1alpha1",
    )


def test_lifecycle_rotates_records_and_artifacts_before_activation(tmp_path: Path) -> None:
    lifecycle, records, artifacts, keys, first, second = setup_lifecycle(tmp_path)
    records.put(b"record", record_context(), first.encryption_ref)
    artifacts.put(OWNER_ID, PROJECT_ID, ARTIFACT_ID, b"artifact", first.encryption_ref)

    result = lifecycle.rotate(OWNER_ID, PROJECT_ID, 2)

    assert result.records_rotated == 1
    assert result.artifacts_rotated == 1
    assert keys.get_active(OWNER_ID, PROJECT_ID).key_version == 2
    assert records.get(record_context()) == b"record"
    assert artifacts.get(OWNER_ID, PROJECT_ID, ARTIFACT_ID) == b"artifact"
    assert second.key_version == 2


def test_crypto_delete_removes_current_ciphertext_then_wrapped_keys(tmp_path: Path) -> None:
    lifecycle, records, artifacts, keys, first, _ = setup_lifecycle(tmp_path)
    records.put(b"record", record_context(), first.encryption_ref)
    artifacts.put(OWNER_ID, PROJECT_ID, ARTIFACT_ID, b"artifact", first.encryption_ref)

    result = lifecycle.crypto_delete(OWNER_ID, PROJECT_ID)

    assert result.records_deleted == 1
    assert result.artifacts_deleted == 1
    assert result.wrapped_keys_deleted == 2
    assert result.backups_retained is True
    with pytest.raises(EncryptedRecordNotFound):
        records.get(record_context())
    with pytest.raises(EncryptedArtifactNotFound):
        artifacts.get(OWNER_ID, PROJECT_ID, ARTIFACT_ID)
    with pytest.raises(WrappedKeyNotFound):
        keys.get_active(OWNER_ID, PROJECT_ID)
