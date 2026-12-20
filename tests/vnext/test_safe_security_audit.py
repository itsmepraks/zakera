from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.vnext.security.audit import (
    SafeSecurityEvent,
    SecurityEventCategory,
    SecurityEventOutcome,
)


EVENT_ID = "77777777-7777-4777-8777-777777777777"
OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"


def event_data() -> dict:
    return {
        "event_id": EVENT_ID,
        "category": SecurityEventCategory.RECORD_DECRYPTION_FAILED,
        "outcome": SecurityEventOutcome.FAILED,
        "occurred_at": datetime(2026, 12, 19, tzinfo=timezone.utc),
        "owner_scope_id": OWNER_ID,
        "project_id": PROJECT_ID,
    }


def test_security_audit_line_contains_only_allowlisted_metadata() -> None:
    line = SafeSecurityEvent(**event_data()).to_log_line()

    assert "record_decryption_failed" in line
    assert OWNER_ID in line
    assert "message" not in line
    assert "details" not in line


@pytest.mark.parametrize("field", ["message", "prompt", "tool_arguments", "error"])
def test_protected_or_free_form_log_fields_are_rejected(field: str) -> None:
    data = event_data()
    data[field] = "secret owner content"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SafeSecurityEvent(**data)
