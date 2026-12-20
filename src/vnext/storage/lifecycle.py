"""Ordered project-key rotation and crypto-deletion workflows."""

from dataclasses import dataclass

from ..security.envelope import KeyRef
from .encrypted_artifacts import EncryptedArtifactStore
from .encrypted_sqlite import EncryptedSqliteRecordStore
from .wrapped_keys import SqliteWrappedKeyRepository


@dataclass(frozen=True)
class RotationResult:
    key_version: int
    records_rotated: int
    artifacts_rotated: int


@dataclass(frozen=True)
class CryptoDeletionResult:
    records_deleted: int
    artifacts_deleted: int
    wrapped_keys_deleted: int
    backups_retained: bool = True


class ProjectCryptoLifecycle:
    """Keep old keys recoverable until every protected current record is handled."""

    def __init__(
        self,
        records: EncryptedSqliteRecordStore,
        artifacts: EncryptedArtifactStore,
        keys: SqliteWrappedKeyRepository,
    ) -> None:
        self._records = records
        self._artifacts = artifacts
        self._keys = keys

    def rotate(self, owner_scope_id: str, project_id: str, key_version: int) -> RotationResult:
        wrapped = self._keys.get_version(owner_scope_id, project_id, key_version)
        key_ref = KeyRef(wrapped.encryption_key_id, wrapped.key_version)
        records_rotated = self._records.rotate_project(
            owner_scope_id,
            project_id,
            key_ref,
        )
        artifacts_rotated = self._artifacts.rotate_project(
            owner_scope_id,
            project_id,
            key_ref,
        )
        self._keys.activate(owner_scope_id, project_id, key_version)
        return RotationResult(
            key_version=key_version,
            records_rotated=records_rotated,
            artifacts_rotated=artifacts_rotated,
        )

    def crypto_delete(self, owner_scope_id: str, project_id: str) -> CryptoDeletionResult:
        records_deleted = self._records.delete_project(owner_scope_id, project_id)
        artifacts_deleted = self._artifacts.delete_project(owner_scope_id, project_id)
        wrapped_keys_deleted = self._keys.remove_project_keys(owner_scope_id, project_id)
        return CryptoDeletionResult(
            records_deleted=records_deleted,
            artifacts_deleted=artifacts_deleted,
            wrapped_keys_deleted=wrapped_keys_deleted,
        )
