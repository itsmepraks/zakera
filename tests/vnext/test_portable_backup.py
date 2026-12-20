from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.vnext.contracts.project_bundle import ProjectBundle
from src.vnext.security.export import PassphraseExportProtector
from src.vnext.storage.portable_backup import (
    PortableBundleImportError,
    PortableBundleVault,
)


PASSPHRASE = "a long owner-controlled recovery passphrase"
NOW = datetime(2026, 12, 19, tzinfo=timezone.utc)


def bundle() -> ProjectBundle:
    return ProjectBundle.model_validate(
        {
            "schema_version": "zakera.project-bundle/v1alpha1",
            "exported_at": NOW,
            "project": {
                "id": "project-private",
                "title": "Private recovery project",
                "goal": "Restore only after authentication and validation",
                "created_at": NOW,
                "updated_at": NOW,
            },
        }
    )


def vault() -> PortableBundleVault:
    return PortableBundleVault(PassphraseExportProtector())


def test_backup_is_verified_before_atomic_publish_and_restores_staged(tmp_path: Path) -> None:
    backup = tmp_path / "backups" / "project.zakera"

    vault().write_backup(backup, bundle(), PASSPHRASE)
    staged = vault().restore_backup(backup, PASSPHRASE)

    assert staged.bundle == bundle()
    assert len(staged.source_sha256) == 64
    durable = backup.read_bytes()
    assert b"Private recovery project" not in durable
    assert b"Restore only after" not in durable


def test_wrong_passphrase_and_tampering_fail_before_staging(tmp_path: Path) -> None:
    protected = bytearray(vault().protect(bundle(), PASSPHRASE))

    with pytest.raises(PortableBundleImportError):
        vault().stage(bytes(protected), "wrong passphrase")

    protected[-10] ^= 1
    with pytest.raises(PortableBundleImportError):
        vault().stage(bytes(protected), PASSPHRASE)


def test_authenticated_but_invalid_bundle_is_rejected_before_mutation() -> None:
    protected = PassphraseExportProtector().protect(b'{"not":"a bundle"}', PASSPHRASE)

    with pytest.raises(PortableBundleImportError, match="validation failed"):
        vault().stage(protected.model_dump_json().encode("utf-8"), PASSPHRASE)
