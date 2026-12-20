"""Security boundaries for the isolated Zakera vNext package."""

from .audit import (
    SafeSecurityEvent,
    SecurityEventCategory,
    SecurityEventOutcome,
)
from .capabilities import (
    ActionApproval,
    ActionRequest,
    ApprovalVerifier,
    Capability,
    CapabilityDenied,
    CapabilityPolicy,
)
from .checkpoint import (
    CheckpointRollbackError,
    CheckpointSecurityError,
    CheckpointVerificationError,
    SignedChainCheckpoint,
    SigningKeyNotFound,
    SigningKeyRef,
    SystemCheckpointAuthority,
)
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
from .session import (
    InMemoryOwnerSessionStore,
    OwnerSessionCredentials,
    OwnerSessionManager,
    SessionAuthenticationError,
)
from .system_keyring import (
    InsecureKeyringBackend,
    RootKeyAlreadyExists,
    RootKeyCustodyError,
    RootKeyNotFound,
    SystemKeyringKeyProvider,
)

__all__ = [
    "AesGcmRecordCipher",
    "ActionApproval",
    "ActionRequest",
    "ApprovalVerifier",
    "Capability",
    "CapabilityDenied",
    "CapabilityPolicy",
    "CheckpointRollbackError",
    "CheckpointSecurityError",
    "CheckpointVerificationError",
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
    "InMemoryOwnerSessionStore",
    "InsecureKeyringBackend",
    "KeyProvider",
    "KeyRef",
    "NonceReuseError",
    "OwnerSessionCredentials",
    "OwnerSessionManager",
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
    "RootKeyAlreadyExists",
    "RootKeyCustodyError",
    "RootKeyNotFound",
    "SafeSecurityEvent",
    "SecurityEventCategory",
    "SecurityEventOutcome",
    "SessionAuthenticationError",
    "SignedChainCheckpoint",
    "SigningKeyNotFound",
    "SigningKeyRef",
    "SystemCheckpointAuthority",
    "SystemKeyringKeyProvider",
    "WrappedProjectKeySet",
]

