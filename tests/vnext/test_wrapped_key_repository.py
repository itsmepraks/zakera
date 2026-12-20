from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.vnext.security.envelope import AesGcmRecordCipher, KeyRef
from src.vnext.security.keys import ProjectKeyHierarchy
from src.vnext.security.testing import InMemoryKeyProvider
from src.vnext.storage.wrapped_keys import (
    SqliteWrappedKeyRepository,
    WrappedKeyNotFound,
    WrappedProjectKeyProvider,
)


OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
ROOT_REF = KeyRef("11111111-1111-4111-8111-111111111111", 1)


def setup_repository(path: Path):
    root_provider = InMemoryKeyProvider()
    root_provider.add_key(ROOT_REF, AESGCM.generate_key(bit_length=256))
    hierarchy = ProjectKeyHierarchy(AesGcmRecordCipher(root_provider))
    repository = SqliteWrappedKeyRepository(path)
    return hierarchy, repository


def test_wrapped_project_keys_are_durable_and_unwrapped_on_demand(tmp_path: Path) -> None:
    hierarchy, repository = setup_repository(tmp_path / "state.db")
    wrapped, created = hierarchy.create(OWNER_ID, PROJECT_ID, 1, ROOT_REF)
    repository.add(wrapped, activate=True)
    provider = WrappedProjectKeyProvider(repository, hierarchy)

    assert provider.load_aead_key(created.encryption_ref) == created.encryption_key
    assert provider.load_integrity_key(OWNER_ID, PROJECT_ID) == created.integrity_key
    assert repository.get_active(OWNER_ID, PROJECT_ID) == wrapped


def test_key_activation_and_crypto_deletion_are_explicit(tmp_path: Path) -> None:
    hierarchy, repository = setup_repository(tmp_path / "state.db")
    first, first_material = hierarchy.create(OWNER_ID, PROJECT_ID, 1, ROOT_REF)
    second, second_material = hierarchy.create(OWNER_ID, PROJECT_ID, 2, ROOT_REF)
    repository.add(first, activate=True)
    repository.add(second)

    repository.activate(OWNER_ID, PROJECT_ID, 2)

    assert repository.get_active(OWNER_ID, PROJECT_ID) == second
    assert repository.list_versions(OWNER_ID, PROJECT_ID) == [1, 2]
    assert repository.remove_project_keys(OWNER_ID, PROJECT_ID) == 2
    with pytest.raises(WrappedKeyNotFound):
        repository.get_by_encryption_ref(first_material.encryption_ref)
    with pytest.raises(WrappedKeyNotFound):
        repository.get_by_encryption_ref(second_material.encryption_ref)
