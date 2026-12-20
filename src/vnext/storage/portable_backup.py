"""Verified encrypted backups and non-mutating staged project-bundle imports."""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from ..contracts.project_bundle import ProjectBundle
from ..security.canonical import canonical_json_bytes
from ..security.export import (
    MAX_EXPORT_CIPHERTEXT_B64_CHARS,
    ExportProtectionError,
    PassphraseExport,
    PassphraseExportProtector,
)


MAX_PROTECTED_BUNDLE_BYTES = MAX_EXPORT_CIPHERTEXT_B64_CHARS + 16 * 1024


class PortableBundleBackupError(Exception):
    """Base class for encrypted backup and staged-import failures."""


class PortableBundleImportError(PortableBundleBackupError):
    """Raised when an encrypted bundle cannot be authenticated and validated."""


@dataclass(frozen=True)
class StagedProjectBundle:
    """Validated import candidate that has not mutated canonical project state."""

    source_sha256: str
    bundle: ProjectBundle = field(repr=False)


class PortableBundleVault:
    """Create, verify, stage, and atomically store encrypted project bundles."""

    def __init__(self, protector: PassphraseExportProtector) -> None:
        self._protector = protector

    def protect(self, bundle: ProjectBundle, passphrase: str) -> bytes:
        plaintext = canonical_json_bytes(bundle.model_dump(mode="json"))
        envelope = self._protector.protect(plaintext, passphrase)
        return canonical_json_bytes(envelope.model_dump(mode="json"))

    def stage(self, protected: bytes, passphrase: str) -> StagedProjectBundle:
        if not isinstance(protected, bytes) or len(protected) > MAX_PROTECTED_BUNDLE_BYTES:
            raise PortableBundleImportError("protected bundle exceeds the import limit")
        source_sha256 = hashlib.sha256(protected).hexdigest()
        try:
            envelope = PassphraseExport.model_validate_json(protected)
            plaintext = self._protector.unprotect(envelope, passphrase)
            bundle = ProjectBundle.model_validate_json(plaintext)
        except (ValidationError, ExportProtectionError, ValueError) as exc:
            raise PortableBundleImportError(
                "protected bundle authentication or validation failed"
            ) from exc
        return StagedProjectBundle(source_sha256=source_sha256, bundle=bundle)

    def write_backup(
        self,
        path: Path,
        bundle: ProjectBundle,
        passphrase: str,
    ) -> None:
        target = Path(path)
        _prepare_parent(target.parent)
        protected = self.protect(bundle, passphrase)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".backup-",
            suffix=".tmp",
            dir=target.parent,
        )
        temporary = Path(temporary_name)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(protected)
                handle.flush()
                os.fsync(handle.fileno())
            self.stage(temporary.read_bytes(), passphrase)
            os.replace(temporary, target)
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            if temporary.exists():
                temporary.unlink()

    def restore_backup(self, path: Path, passphrase: str) -> StagedProjectBundle:
        target = Path(path)
        if target.is_symlink():
            raise PortableBundleImportError("backup path cannot be a symbolic link")
        try:
            if target.stat().st_size > MAX_PROTECTED_BUNDLE_BYTES:
                raise PortableBundleImportError("protected bundle exceeds the import limit")
            protected = target.read_bytes()
        except FileNotFoundError as exc:
            raise PortableBundleImportError("protected bundle was not found") from exc
        return self.stage(protected, passphrase)


def _prepare_parent(path: Path) -> None:
    if path.is_symlink():
        raise PortableBundleBackupError("backup directory cannot be a symbolic link")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
