"""SQLite storage for authenticated ciphertext envelopes only."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List

from pydantic import ValidationError

from ..security.canonical import canonical_json_bytes
from ..security.envelope import (
    AesGcmRecordCipher,
    EncryptedRecord,
    KeyRef,
    RecordContext,
    SecurityEnvelopeError,
)


class EncryptedStorageError(Exception):
    """Base class for durable encrypted-record failures."""


class EncryptedRecordNotFound(EncryptedStorageError):
    """Raised when a requested opaque record identifier is absent."""


class EncryptedRecordCorrupt(EncryptedStorageError):
    """Raised when durable ciphertext or routing metadata is invalid."""


class EncryptedRotationError(EncryptedStorageError):
    """Raised when transactional record rotation cannot complete."""


class EncryptedSqliteRecordStore:
    """Persist protected record bodies only as authenticated ciphertext."""

    def __init__(self, database_path: Path, cipher: AesGcmRecordCipher) -> None:
        self._database_path = Path(database_path)
        self._cipher = cipher
        self._prepare_parent()
        self._initialize()

    def put(self, plaintext: bytes, context: RecordContext, key_ref: KeyRef) -> None:
        envelope = self._cipher.encrypt(plaintext, context, key_ref)
        serialized = canonical_json_bytes(envelope.model_dump(mode="json"))
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO encrypted_records (
                    owner_scope_id, project_id, record_type, record_id,
                    schema_version, key_id, key_version, envelope_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_scope_id, project_id, record_type, record_id)
                DO UPDATE SET
                    schema_version = excluded.schema_version,
                    key_id = excluded.key_id,
                    key_version = excluded.key_version,
                    envelope_json = excluded.envelope_json
                """,
                (
                    context.owner_scope_id,
                    context.project_id,
                    context.record_type,
                    context.record_id,
                    context.schema_version,
                    key_ref.key_id,
                    key_ref.key_version,
                    serialized,
                ),
            )

    def get(self, context: RecordContext) -> bytes:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT envelope_json
                FROM encrypted_records
                WHERE owner_scope_id = ? AND project_id = ?
                  AND record_type = ? AND record_id = ?
                """,
                (
                    context.owner_scope_id,
                    context.project_id,
                    context.record_type,
                    context.record_id,
                ),
            ).fetchone()
        if row is None:
            raise EncryptedRecordNotFound("encrypted record was not found")
        try:
            envelope = EncryptedRecord.model_validate_json(row[0])
            if envelope.context.schema_version != context.schema_version:
                raise EncryptedRecordCorrupt("encrypted record schema version does not match")
            return self._cipher.decrypt(envelope, context)
        except EncryptedRecordCorrupt:
            raise
        except (ValidationError, SecurityEnvelopeError, ValueError) as exc:
            raise EncryptedRecordCorrupt("encrypted record authentication failed") from exc

    def list_record_ids(
        self,
        owner_scope_id: str,
        project_id: str,
        record_type: str,
    ) -> List[str]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT record_id
                FROM encrypted_records
                WHERE owner_scope_id = ? AND project_id = ? AND record_type = ?
                ORDER BY record_id
                """,
                (owner_scope_id, project_id, record_type),
            ).fetchall()
        return [row[0] for row in rows]

    def delete(self, context: RecordContext) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM encrypted_records
                WHERE owner_scope_id = ? AND project_id = ?
                  AND record_type = ? AND record_id = ?
                """,
                (
                    context.owner_scope_id,
                    context.project_id,
                    context.record_type,
                    context.record_id,
                ),
            )
        return cursor.rowcount == 1

    def rotate_project(
        self,
        owner_scope_id: str,
        project_id: str,
        new_key_ref: KeyRef,
    ) -> int:
        """Re-encrypt every project record in one rollback-safe SQLite transaction."""

        try:
            with self._connect() as connection:
                rows = connection.execute(
                    """
                    SELECT record_type, record_id, schema_version, envelope_json
                    FROM encrypted_records
                    WHERE owner_scope_id = ? AND project_id = ?
                    ORDER BY record_type, record_id
                    """,
                    (owner_scope_id, project_id),
                ).fetchall()
                for record_type, record_id, schema_version, serialized in rows:
                    context = RecordContext(
                        owner_scope_id=owner_scope_id,
                        project_id=project_id,
                        record_type=record_type,
                        record_id=record_id,
                        schema_version=schema_version,
                    )
                    envelope = EncryptedRecord.model_validate_json(serialized)
                    plaintext = self._cipher.decrypt(envelope, context)
                    rotated = self._cipher.encrypt(plaintext, context, new_key_ref)
                    connection.execute(
                        """
                        UPDATE encrypted_records
                        SET key_id = ?, key_version = ?, envelope_json = ?
                        WHERE owner_scope_id = ? AND project_id = ?
                          AND record_type = ? AND record_id = ?
                        """,
                        (
                            new_key_ref.key_id,
                            new_key_ref.key_version,
                            canonical_json_bytes(rotated.model_dump(mode="json")),
                            owner_scope_id,
                            project_id,
                            record_type,
                            record_id,
                        ),
                    )
                return len(rows)
        except (ValidationError, SecurityEnvelopeError, ValueError, sqlite3.Error) as exc:
            raise EncryptedRotationError("project key rotation failed and was rolled back") from exc

    def delete_project(self, owner_scope_id: str, project_id: str) -> int:
        """Delete all encrypted records for one opaque project scope."""

        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM encrypted_records
                WHERE owner_scope_id = ? AND project_id = ?
                """,
                (owner_scope_id, project_id),
            )
        return cursor.rowcount

    def _prepare_parent(self) -> None:
        self._database_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.chmod(self._database_path.parent, 0o700)
        except OSError:
            pass

    def _initialize(self) -> None:
        if not self._database_path.exists():
            descriptor = os.open(
                self._database_path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
            os.close(descriptor)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS encrypted_records (
                    owner_scope_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    record_type TEXT NOT NULL,
                    record_id TEXT NOT NULL,
                    schema_version TEXT NOT NULL,
                    key_id TEXT NOT NULL,
                    key_version INTEGER NOT NULL CHECK (key_version >= 1),
                    envelope_json BLOB NOT NULL,
                    PRIMARY KEY (owner_scope_id, project_id, record_type, record_id)
                ) WITHOUT ROWID
                """
            )
        try:
            os.chmod(self._database_path, 0o600)
        except OSError:
            pass

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._database_path)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA secure_delete = ON")
            with connection:
                yield connection
        finally:
            connection.close()
