from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient

from src.vnext.api.app import MAX_REQUEST_BODY_BYTES, VNextApiServices, create_vnext_app
from src.vnext.security.envelope import AesGcmRecordCipher, KeyRef
from src.vnext.security.keys import ProjectKeyHierarchy
from src.vnext.security.session import InMemoryOwnerSessionStore, OwnerSessionManager
from src.vnext.security.testing import InMemoryKeyProvider
from src.vnext.storage.encrypted_sqlite import EncryptedSqliteRecordStore
from src.vnext.storage.wrapped_keys import (
    SqliteWrappedKeyRepository,
    WrappedProjectKeyProvider,
)


OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
RECORD_ID = "77777777-7777-4777-8777-777777777777"
ROOT_REF = KeyRef("11111111-1111-4111-8111-111111111111", 1)
NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)


def setup_client(tmp_path: Path):
    root_provider = InMemoryKeyProvider()
    root_provider.add_key(ROOT_REF, AESGCM.generate_key(bit_length=256))
    hierarchy = ProjectKeyHierarchy(AesGcmRecordCipher(root_provider))
    keys = SqliteWrappedKeyRepository(tmp_path / "keys.db")
    wrapped, _ = hierarchy.create(OWNER_ID, PROJECT_ID, 1, ROOT_REF)
    keys.add(wrapped, activate=True)
    project_provider = WrappedProjectKeyProvider(keys, hierarchy)
    records = EncryptedSqliteRecordStore(
        tmp_path / "records.db",
        AesGcmRecordCipher(project_provider),
    )
    sessions = OwnerSessionManager(InMemoryOwnerSessionStore())
    credentials = sessions.issue_after_owner_authentication(OWNER_ID)
    app = create_vnext_app(VNextApiServices(sessions, records, keys))
    return TestClient(app), credentials, tmp_path / "records.db"


def bundle() -> dict:
    return {
        "schema_version": "zakera.project-bundle/v1alpha1",
        "exported_at": NOW.isoformat(),
        "project": {
            "id": "private-project",
            "title": "Private API project",
            "goal": "Persist through the encrypted owner boundary",
            "created_at": NOW.isoformat(),
            "updated_at": NOW.isoformat(),
        },
    }


def auth_headers(credentials, csrf: bool = False) -> dict:
    headers = {"Authorization": f"Bearer {credentials.session_token}"}
    if csrf:
        headers["X-CSRF-Token"] = credentials.csrf_token
    return headers


def test_bundle_api_requires_session_and_csrf_then_round_trips_encrypted(
    tmp_path: Path,
) -> None:
    client, credentials, database_path = setup_client(tmp_path)
    endpoint = f"/vnext/projects/{PROJECT_ID}/bundles/{RECORD_ID}"

    assert client.put(endpoint, json=bundle()).status_code == 401
    assert client.put(endpoint, json=bundle(), headers=auth_headers(credentials)).status_code == 401
    assert (
        client.put(
            endpoint,
            json=bundle(),
            headers=auth_headers(credentials, csrf=True),
        ).status_code
        == 204
    )
    response = client.get(endpoint, headers=auth_headers(credentials))

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["project"]["title"] == "Private API project"
    durable = database_path.read_bytes()
    assert b"Private API project" not in durable
    assert b"Persist through the encrypted" not in durable


def test_validation_errors_do_not_echo_protected_input(tmp_path: Path) -> None:
    client, credentials, _ = setup_client(tmp_path)
    endpoint = f"/vnext/projects/{PROJECT_ID}/bundles/{RECORD_ID}"
    invalid = bundle()
    invalid["project"]["goal"] = "secret invalid input"
    invalid["project"].pop("title")

    response = client.put(
        endpoint,
        json=invalid,
        headers=auth_headers(credentials, csrf=True),
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "request validation failed"}
    assert "secret invalid input" not in response.text


def test_authentication_runs_before_protected_body_validation(tmp_path: Path) -> None:
    client, _, _ = setup_client(tmp_path)
    endpoint = f"/vnext/projects/{PROJECT_ID}/bundles/{RECORD_ID}"

    response = client.put(endpoint, json={"secret": "unauthenticated protected input"})

    assert response.status_code == 401
    assert "protected input" not in response.text


def test_request_size_is_bounded_before_json_parsing(tmp_path: Path) -> None:
    client, credentials, _ = setup_client(tmp_path)
    endpoint = f"/vnext/projects/{PROJECT_ID}/bundles/{RECORD_ID}"

    response = client.put(
        endpoint,
        content=b"{}",
        headers={
            **auth_headers(credentials, csrf=True),
            "Content-Type": "application/json",
            "Content-Length": str(MAX_REQUEST_BODY_BYTES + 1),
        },
    )

    assert response.status_code == 413


def test_status_confirms_execution_is_disabled(tmp_path: Path) -> None:
    client, credentials, _ = setup_client(tmp_path)

    response = client.get("/vnext/status", headers=auth_headers(credentials))

    assert response.json() == {"status": "pre-alpha", "execution_enabled": False}
