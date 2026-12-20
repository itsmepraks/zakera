"""Security boundaries for the isolated Zakera vNext package."""

from .envelope import (
    AesGcmRecordCipher,
    EncryptedRecord,
    InvalidKeyMaterial,
    InvalidNonce,
    KeyProvider,
    KeyRef,
    NonceReuseError,
    RecordContext,
    RecordContextMismatch,
    RecordDecryptionError,
    RecordTooLarge,
)
from .export import (
    ExportAuthenticationError,
    ExportTooLarge,
    InvalidExportPassphrase,
    PassphraseExport,
    PassphraseExportProtector,
)
from .integrity import ChainHead, IntegrityChain, IntegrityEntry, IntegrityVerificationError
from .keys import KeyHierarchyError, ProjectKeyHierarchy, ProjectKeyMaterial, WrappedProjectKeySet

__all__ = [
    "AesGcmRecordCipher",
    "EncryptedRecord",
    "ExportAuthenticationError",
    "ExportTooLarge",
    "InvalidKeyMaterial",
    "InvalidNonce",
    "InvalidExportPassphrase",
    "ChainHead",
    "IntegrityChain",
    "IntegrityEntry",
    "IntegrityVerificationError",
    "KeyProvider",
    "KeyRef",
    "NonceReuseError",
    "PassphraseExport",
    "PassphraseExportProtector",
    "KeyHierarchyError",
    "ProjectKeyHierarchy",
    "ProjectKeyMaterial",
    "RecordContext",
    "RecordContextMismatch",
    "RecordDecryptionError",
    "RecordTooLarge",
    "WrappedProjectKeySet",
]

