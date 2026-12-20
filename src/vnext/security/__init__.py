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
from .integrity import ChainHead, IntegrityChain, IntegrityEntry, IntegrityVerificationError
from .keys import KeyHierarchyError, ProjectKeyHierarchy, ProjectKeyMaterial, WrappedProjectKeySet

__all__ = [
    "AesGcmRecordCipher",
    "EncryptedRecord",
    "InvalidKeyMaterial",
    "InvalidNonce",
    "ChainHead",
    "IntegrityChain",
    "IntegrityEntry",
    "IntegrityVerificationError",
    "KeyProvider",
    "KeyRef",
    "NonceReuseError",
    "KeyHierarchyError",
    "ProjectKeyHierarchy",
    "ProjectKeyMaterial",
    "RecordContext",
    "RecordContextMismatch",
    "RecordDecryptionError",
    "RecordTooLarge",
    "WrappedProjectKeySet",
]

