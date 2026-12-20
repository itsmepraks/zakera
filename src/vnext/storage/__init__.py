"""Durable storage boundaries for Zakera vNext."""

from .encrypted_artifacts import (
    EncryptedArtifactCorrupt,
    EncryptedArtifactNotFound,
    EncryptedArtifactRotationError,
    EncryptedArtifactStore,
)
from .encrypted_sqlite import (
    EncryptedRecordNotFound,
    EncryptedRotationError,
    EncryptedSqliteRecordStore,
)
from .portable_backup import (
    PortableBundleImportError,
    PortableBundleVault,
    StagedProjectBundle,
)
from .lifecycle import (
    CryptoDeletionResult,
    ProjectCryptoLifecycle,
    RotationResult,
)
from .wrapped_keys import (
    SqliteWrappedKeyRepository,
    WrappedKeyNotFound,
    WrappedProjectKeyProvider,
)

__all__ = [
    "EncryptedArtifactCorrupt",
    "EncryptedArtifactNotFound",
    "EncryptedArtifactRotationError",
    "EncryptedArtifactStore",
    "EncryptedRecordNotFound",
    "EncryptedRotationError",
    "EncryptedSqliteRecordStore",
    "PortableBundleImportError",
    "PortableBundleVault",
    "ProjectCryptoLifecycle",
    "CryptoDeletionResult",
    "RotationResult",
    "StagedProjectBundle",
    "SqliteWrappedKeyRepository",
    "WrappedKeyNotFound",
    "WrappedProjectKeyProvider",
]
