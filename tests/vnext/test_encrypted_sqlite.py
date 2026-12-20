import os
import sqlite3
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.vnext.security.envelope import AesGcmRecordCipher, KeyRef, RecordContext
from src.vnext.security.testing import InMemoryKeyProvider
from src.vnext.storage.encrypted_sqlite import (
    EncryptedRecordCorrupt,
    EncryptedRecordNotFound,
    EncryptedRotationError,
    EncryptedSqliteRecordStore,
)


OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
RECORD_ID = "77777777-7777-4777-8777-777777777777"
KEY_REF = KeyRef("44444444-4444-4444-8444-444444444444", 1)
NEW_KEY_REF = KeyRef("55555555-5555-4555-8555-555555555555", 2)
PLAINTEXT = b'{"title":"private launch","goal":"do not leak this phrase"}'


def create_store(path: Path) -> EncryptedSqliteRecordStore:
    provider = InMemoryKeyProvider()
    provider.add_key(KEY_REF, AESGCM.generate_key(bit_length=256))
    return EncryptedSqliteRecordStore(path, AesGcmRecordCipher(provider))


def create_rotatable_store(path: Path) -> EncryptedSqliteRecordStore:
    provider = InMemoryKeyProvider()
    provider.add_key(KEY_REF, AESGCM.generate_key(bit_length=256))
    provider.add_key(NEW_KEY_REF, AESGCM.generate_key(bit_length=256))
    return EncryptedSqliteRecordStore(path, AesGcmRecordCipher(provider))


def context() -> RecordContext:
    return RecordContext(
        owner_scope_id=OWNER_ID,
        project_id=PROJECT_ID,
        record_type="project_bundle",
        record_id=RECORD_ID,
        schema_version="zakera.project-bundle/v1alpha1",
    )


def test_encrypted_record_round_trips(tmp_path: Path) -> None:
    store = create_store(tmp_path / "state" / "zakera.db")

    store.put(PLAINTEXT, context(), KEY_REF)

    assert store.get(context()) == PLAINTEXT
    assert store.list_record_ids(OWNER_ID, PROJECT_ID, "project_bundle") == [RECORD_ID]


def test_database_contains_no_protected_plaintext(tmp_path: Path) -> None:
    database_path = tmp_path / "zakera.db"
    store = create_store(database_path)
    store.put(PLAINTEXT, context(), KEY_REF)

    durable_bytes = b"".join(
        path.read_bytes() for path in database_path.parent.iterdir() if path.is_file()
    )

    assert b"private launch" not in durable_bytes
    assert b"do not leak this phrase" not in durable_bytes
    assert PLAINTEXT not in durable_bytes


def test_database_permissions_are_owner_only(tmp_path: Path) -> None:
    database_path = tmp_path / "state" / "zakera.db"
    create_store(database_path)

    assert os.stat(database_path).st_mode & 0o777 == 0o600
    assert os.stat(database_path.parent).st_mode & 0o777 == 0o700


def test_ciphertext_tampering_fails_closed(tmp_path: Path) -> None:
    database_path = tmp_path / "zakera.db"
    store = create_store(database_path)
    store.put(PLAINTEXT, context(), KEY_REF)
    with sqlite3.connect(database_path) as connection:
        serialized = connection.execute(
            "SELECT envelope_json FROM encrypted_records"
        ).fetchone()[0]
        changed = serialized.replace(b'"ciphertext_b64":"', b'"ciphertext_b64":"A', 1)
        connection.execute(
            "UPDATE encrypted_records SET envelope_json = ?",
            (changed,),
        )

    with pytest.raises(EncryptedRecordCorrupt, match="authentication failed"):
        store.get(context())


def test_missing_and_deleted_records_do_not_return_plaintext(tmp_path: Path) -> None:
    store = create_store(tmp_path / "zakera.db")

    with pytest.raises(EncryptedRecordNotFound):
        store.get(context())


def test_project_rotation_reencrypts_records_with_the_new_key(tmp_path: Path) -> None:
    database_path = tmp_path / "zakera.db"
    store = create_rotatable_store(database_path)
    first = context()
    second = first.model_copy(
        update={"record_id": "88888888-8888-4888-8888-888888888888"}
    )
    store.put(b"one", first, KEY_REF)
    store.put(b"two", second, KEY_REF)

    assert store.rotate_project(OWNER_ID, PROJECT_ID, NEW_KEY_REF) == 2

    assert store.get(first) == b"one"
    assert store.get(second) == b"two"
    with sqlite3.connect(database_path) as connection:
        versions = connection.execute(
            "SELECT DISTINCT key_version FROM encrypted_records"
        ).fetchall()
    assert versions == [(2,)]


def test_interrupted_rotation_rolls_back_every_record(tmp_path: Path) -> None:
    database_path = tmp_path / "zakera.db"
    store = create_rotatable_store(database_path)
    first = context()
    second = first.model_copy(
        update={"record_id": "88888888-8888-4888-8888-888888888888"}
    )
    store.put(b"one", first, KEY_REF)
    store.put(b"two", second, KEY_REF)
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            UPDATE encrypted_records SET envelope_json = ?
            WHERE record_id = ?
            """,
            (b"invalid", second.record_id),
        )

    with pytest.raises(EncryptedRotationError, match="rolled back"):
        store.rotate_project(OWNER_ID, PROJECT_ID, NEW_KEY_REF)

    with sqlite3.connect(database_path) as connection:
        versions = connection.execute(
            "SELECT record_id, key_version FROM encrypted_records ORDER BY record_id"
        ).fetchall()
    assert versions == [(first.record_id, 1), (second.record_id, 1)]
    assert store.get(first) == b"one"

    store.put(PLAINTEXT, context(), KEY_REF)
    assert store.delete(context()) is True
    assert store.delete(context()) is False
    with pytest.raises(EncryptedRecordNotFound):
        store.get(context())
