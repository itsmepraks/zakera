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
from .disclosure import (
    DisclosureBroker,
    DisclosureLimitExceeded,
    DisclosureNotAuthorized,
    DisclosurePlan,
    RuntimeDisclosure,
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
    "DisclosureBroker",
    "DisclosureLimitExceeded",
    "DisclosureNotAuthorized",
    "DisclosurePlan",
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
    "RuntimeDisclosure",
    "WrappedProjectKeySet",
]

