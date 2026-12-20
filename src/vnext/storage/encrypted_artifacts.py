"""Atomic encrypted artifact storage with opaque filesystem paths."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from pydantic import ValidationError

from ..security.canonical import canonical_json_bytes
from ..security.envelope import (
    AesGcmRecordCipher,
    EncryptedRecord,
    KeyRef,
    MAX_CIPHERTEXT_B64_CHARS,
    RecordContext,
    SecurityEnvelopeError,
)


ARTIFACT_SCHEMA_VERSION = "zakera.artifact-blob/v1alpha1"
MAX_ARTIFACT_ENVELOPE_BYTES = MAX_CIPHERTEXT_B64_CHARS + 4096


class EncryptedArtifactError(Exception):
    """Base class for encrypted artifact failures."""


class EncryptedArtifactNotFound(EncryptedArtifactError):
    """Raised when an opaque artifact identifier is absent."""


class EncryptedArtifactCorrupt(EncryptedArtifactError):
    """Raised when an artifact envelope fails validation or authentication."""


class EncryptedArtifactRotationError(EncryptedArtifactError):
    """Raised before publishing an incomplete artifact-key rotation."""


class EncryptedArtifactStore:
    """Persist artifact bytes only as authenticated ciphertext envelopes."""

    def __init__(self, root: Path, cipher: AesGcmRecordCipher) -> None:
        self._root = Path(root)
        self._cipher = cipher
        if self._root.is_symlink():
            raise EncryptedArtifactError("artifact root cannot be a symbolic link")
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self._root, 0o700)

    def put(
        self,
        owner_scope_id: str,
        project_id: str,
        artifact_id: str,
        plaintext: bytes,
        key_ref: KeyRef,
    ) -> None:
        context = _artifact_context(owner_scope_id, project_id, artifact_id)
        envelope = self._cipher.encrypt(plaintext, context, key_ref)
        serialized = canonical_json_bytes(envelope.model_dump(mode="json"))
        target = self._path(context, create_parent=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".artifact-",
            suffix=".tmp",
            dir=target.parent,
        )
        temporary = Path(temporary_name)
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(serialized)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            if temporary.exists():
                temporary.unlink()

    def get(self, owner_scope_id: str, project_id: str, artifact_id: str) -> bytes:
        context = _artifact_context(owner_scope_id, project_id, artifact_id)
        target = self._path(context)
        if target.is_symlink():
            raise EncryptedArtifactCorrupt("artifact path cannot be a symbolic link")
        try:
            if target.stat().st_size > MAX_ARTIFACT_ENVELOPE_BYTES:
                raise EncryptedArtifactCorrupt("encrypted artifact exceeds the size limit")
            serialized = target.read_bytes()
        except FileNotFoundError as exc:
            raise EncryptedArtifactNotFound("encrypted artifact was not found") from exc
        try:
            envelope = EncryptedRecord.model_validate_json(serialized)
            return self._cipher.decrypt(envelope, context)
        except (ValidationError, SecurityEnvelopeError, ValueError) as exc:
            raise EncryptedArtifactCorrupt("artifact authentication failed") from exc

    def delete(self, owner_scope_id: str, project_id: str, artifact_id: str) -> bool:
        context = _artifact_context(owner_scope_id, project_id, artifact_id)
        target = self._path(context)
        if target.is_symlink():
            raise EncryptedArtifactCorrupt("artifact path cannot be a symbolic link")
        try:
            target.unlink()
            return True
        except FileNotFoundError:
            return False

    def rotate_project(
        self,
        owner_scope_id: str,
        project_id: str,
        new_key_ref: KeyRef,
    ) -> int:
        """Stage every rotated artifact before replacing any current envelope."""

        project_directory = self._root / owner_scope_id / project_id
        if project_directory.is_symlink():
            raise EncryptedArtifactRotationError(
                "artifact project directory cannot be a symbolic link"
            )
        if not project_directory.exists():
            return 0
        for orphan in project_directory.glob(".*.rotate"):
            orphan.unlink()
        targets = sorted(project_directory.glob("*.zakera"))
        staged = []
        try:
            for target in targets:
                if target.is_symlink() or target.stat().st_size > MAX_ARTIFACT_ENVELOPE_BYTES:
                    raise EncryptedArtifactRotationError("artifact rotation input is invalid")
                context = _artifact_context(owner_scope_id, project_id, target.stem)
                envelope = EncryptedRecord.model_validate_json(target.read_bytes())
                plaintext = self._cipher.decrypt(envelope, context)
                rotated = self._cipher.encrypt(plaintext, context, new_key_ref)
                staged_path = project_directory / f".{target.stem}.rotate"
                with staged_path.open("xb") as handle:
                    os.chmod(staged_path, 0o600)
                    handle.write(canonical_json_bytes(rotated.model_dump(mode="json")))
                    handle.flush()
                    os.fsync(handle.fileno())
                staged.append((staged_path, target))
            for staged_path, target in staged:
                os.replace(staged_path, target)
            return len(targets)
        except EncryptedArtifactRotationError:
            raise
        except (OSError, ValidationError, SecurityEnvelopeError, ValueError) as exc:
            raise EncryptedArtifactRotationError(
                "artifact key rotation failed before complete publication"
            ) from exc
        finally:
            for staged_path, _ in staged:
                if staged_path.exists():
                    staged_path.unlink()

    def delete_project(self, owner_scope_id: str, project_id: str) -> int:
        """Delete ciphertext artifacts without following arbitrary directory trees."""

        _artifact_context(
            owner_scope_id,
            project_id,
            "00000000-0000-4000-8000-000000000000",
        )
        project_directory = self._root / owner_scope_id / project_id
        if project_directory.is_symlink():
            raise EncryptedArtifactError("artifact project directory cannot be a symbolic link")
        if not project_directory.exists():
            return 0
        removed = 0
        for pattern in ("*.zakera", ".*.rotate"):
            for target in project_directory.glob(pattern):
                target.unlink()
                if pattern == "*.zakera":
                    removed += 1
        project_directory.rmdir()
        owner_directory = project_directory.parent
        try:
            owner_directory.rmdir()
        except OSError:
            pass
        return removed

    def _path(self, context: RecordContext, create_parent: bool = False) -> Path:
        parent = self._root / context.owner_scope_id / context.project_id
        if create_parent:
            owner_directory = self._root / context.owner_scope_id
            _prepare_directory(owner_directory)
            _prepare_directory(parent)
        return parent / f"{context.record_id}.zakera"


def _artifact_context(
    owner_scope_id: str,
    project_id: str,
    artifact_id: str,
) -> RecordContext:
    return RecordContext(
        owner_scope_id=owner_scope_id,
        project_id=project_id,
        record_type="artifact_blob",
        record_id=artifact_id,
        schema_version=ARTIFACT_SCHEMA_VERSION,
    )


def _prepare_directory(path: Path) -> None:
    if path.is_symlink():
        raise EncryptedArtifactError("artifact directories cannot be symbolic links")
    path.mkdir(mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
