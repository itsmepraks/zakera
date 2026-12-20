"""Durable wrapped project keys and on-demand project-key access."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Optional

from pydantic import ValidationError

from ..security.envelope import GCM_NONCE_BYTES, KeyProvider, KeyRef
from ..security.keys import ProjectKeyHierarchy, WrappedProjectKeySet


MAX_WRAPPED_KEY_JSON_BYTES = 64 * 1024


class WrappedKeyRepositoryError(Exception):
    """Base class for durable wrapped-key failures."""


class WrappedKeyNotFound(WrappedKeyRepositoryError):
    """Raised when a project key reference is unavailable."""


class SqliteWrappedKeyRepository:
    """Store root-encrypted project keys with one active version per project."""

    def __init__(self, database_path: Path) -> None:
        self._database_path = Path(database_path)
        self._initialize()

    def add(self, wrapped: WrappedProjectKeySet, activate: bool = False) -> None:
        serialized = wrapped.model_dump_json().encode("utf-8")
        if len(serialized) > MAX_WRAPPED_KEY_JSON_BYTES:
            raise WrappedKeyRepositoryError("wrapped key set exceeds the size limit")
        with self._connect() as connection:
            if activate:
                connection.execute(
                    """
                    UPDATE wrapped_project_keys SET active = 0
                    WHERE owner_scope_id = ? AND project_id = ?
                    """,
                    (wrapped.owner_scope_id, wrapped.project_id),
                )
            try:
                connection.execute(
                    """
                    INSERT INTO wrapped_project_keys (
                        owner_scope_id, project_id, key_set_id, key_version,
                        encryption_key_id, integrity_key_id, wrapped_json, active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        wrapped.owner_scope_id,
                        wrapped.project_id,
                        wrapped.key_set_id,
                        wrapped.key_version,
                        wrapped.encryption_key_id,
                        wrapped.integrity_key_id,
                        serialized,
                        int(activate),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise WrappedKeyRepositoryError("wrapped key version already exists") from exc

    def get_by_encryption_ref(self, key_ref: KeyRef) -> WrappedProjectKeySet:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT wrapped_json FROM wrapped_project_keys
                WHERE encryption_key_id = ? AND key_version = ?
                """,
                (key_ref.key_id, key_ref.key_version),
            ).fetchone()
        return _parse_row(row)

    def get_active(self, owner_scope_id: str, project_id: str) -> WrappedProjectKeySet:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT wrapped_json FROM wrapped_project_keys
                WHERE owner_scope_id = ? AND project_id = ? AND active = 1
                """,
                (owner_scope_id, project_id),
            ).fetchone()
        return _parse_row(row)

    def get_version(
        self,
        owner_scope_id: str,
        project_id: str,
        key_version: int,
    ) -> WrappedProjectKeySet:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT wrapped_json FROM wrapped_project_keys
                WHERE owner_scope_id = ? AND project_id = ? AND key_version = ?
                """,
                (owner_scope_id, project_id, key_version),
            ).fetchone()
        return _parse_row(row)

    def activate(self, owner_scope_id: str, project_id: str, key_version: int) -> None:
        with self._connect() as connection:
            exists = connection.execute(
                """
                SELECT 1 FROM wrapped_project_keys
                WHERE owner_scope_id = ? AND project_id = ? AND key_version = ?
                """,
                (owner_scope_id, project_id, key_version),
            ).fetchone()
            if exists is None:
                raise WrappedKeyNotFound("wrapped project key was not found")
            connection.execute(
                """
                UPDATE wrapped_project_keys SET active = 0
                WHERE owner_scope_id = ? AND project_id = ?
                """,
                (owner_scope_id, project_id),
            )
            connection.execute(
                """
                UPDATE wrapped_project_keys SET active = 1
                WHERE owner_scope_id = ? AND project_id = ? AND key_version = ?
                """,
                (owner_scope_id, project_id, key_version),
            )

    def list_versions(self, owner_scope_id: str, project_id: str) -> List[int]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT key_version FROM wrapped_project_keys
                WHERE owner_scope_id = ? AND project_id = ?
                ORDER BY key_version
                """,
                (owner_scope_id, project_id),
            ).fetchall()
        return [row[0] for row in rows]

    def remove_project_keys(self, owner_scope_id: str, project_id: str) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM wrapped_project_keys
                WHERE owner_scope_id = ? AND project_id = ?
                """,
                (owner_scope_id, project_id),
            )
        return cursor.rowcount

    def _initialize(self) -> None:
        self._database_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self._database_path.is_symlink():
            raise WrappedKeyRepositoryError("wrapped-key database cannot be a symbolic link")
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
                CREATE TABLE IF NOT EXISTS wrapped_project_keys (
                    owner_scope_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    key_set_id TEXT NOT NULL,
                    key_version INTEGER NOT NULL CHECK (key_version >= 1),
                    encryption_key_id TEXT NOT NULL,
                    integrity_key_id TEXT NOT NULL,
                    wrapped_json BLOB NOT NULL,
                    active INTEGER NOT NULL CHECK (active IN (0, 1)),
                    PRIMARY KEY (owner_scope_id, project_id, key_version),
                    UNIQUE (encryption_key_id, key_version)
                ) WITHOUT ROWID
                """
            )
            connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_key_per_project
                ON wrapped_project_keys(owner_scope_id, project_id)
                WHERE active = 1
                """
            )
        os.chmod(self._database_path, 0o600)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._database_path)
        try:
            connection.execute("PRAGMA secure_delete = ON")
            with connection:
                yield connection
        finally:
            connection.close()


class WrappedProjectKeyProvider(KeyProvider):
    """Unwrap only the project key referenced by a record operation."""

    def __init__(
        self,
        repository: SqliteWrappedKeyRepository,
        hierarchy: ProjectKeyHierarchy,
    ) -> None:
        self._repository = repository
        self._hierarchy = hierarchy

    def load_aead_key(self, key_ref: KeyRef) -> bytes:
        wrapped = self._repository.get_by_encryption_ref(key_ref)
        material = self._hierarchy.unwrap(wrapped)
        if material.encryption_ref != key_ref:
            raise WrappedKeyRepositoryError("unwrapped project key reference does not match")
        return material.encryption_key

    def reserve_nonce(self, key_ref: KeyRef) -> bytes:
        self.load_aead_key(key_ref)
        return os.urandom(GCM_NONCE_BYTES)

    def load_integrity_key(self, owner_scope_id: str, project_id: str) -> bytes:
        return self._hierarchy.unwrap(
            self._repository.get_active(owner_scope_id, project_id)
        ).integrity_key


def _parse_row(row: Optional[tuple]) -> WrappedProjectKeySet:
    if row is None:
        raise WrappedKeyNotFound("wrapped project key was not found")
    serialized = row[0]
    if len(serialized) > MAX_WRAPPED_KEY_JSON_BYTES:
        raise WrappedKeyRepositoryError("wrapped key set exceeds the size limit")
    try:
        return WrappedProjectKeySet.model_validate_json(serialized)
    except (ValidationError, ValueError) as exc:
        raise WrappedKeyRepositoryError("wrapped project key is invalid") from exc
