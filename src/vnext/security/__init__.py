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

__all__ = [
    "AesGcmRecordCipher",
    "EncryptedRecord",
    "InvalidKeyMaterial",
    "InvalidNonce",
    "KeyProvider",
    "KeyRef",
    "NonceReuseError",
    "RecordContext",
    "RecordContextMismatch",
    "RecordDecryptionError",
    "RecordTooLarge",
]

