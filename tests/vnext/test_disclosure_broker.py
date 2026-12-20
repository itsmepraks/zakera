from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.vnext.security.disclosure import (
    DisclosureBroker,
    DisclosureLimitExceeded,
    DisclosureNotAuthorized,
    DisclosurePlan,
    MAX_DISCLOSURE_BYTES,
)
from src.vnext.security.envelope import RecordContext


OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
OTHER_PROJECT_ID = "66666666-6666-4666-8666-666666666666"
RECORD_ID = "77777777-7777-4777-8777-777777777777"
PLAN_ID = "88888888-8888-4888-8888-888888888888"
RECEIPT_ID = "99999999-9999-4999-8999-999999999999"


class AllowAuthorizer:
    def authorize(self, plan: DisclosurePlan) -> None:
        return None


class DenyAuthorizer:
    def authorize(self, plan: DisclosurePlan) -> None:
        raise DisclosureNotAuthorized("owner approval was not validated")


def record_context(project_id: str = PROJECT_ID) -> RecordContext:
    return RecordContext(
        owner_scope_id=OWNER_ID,
        project_id=project_id,
        record_type="project_bundle",
        record_id=RECORD_ID,
        schema_version="zakera.project-bundle/v1alpha1",
    )


def plan(records=None) -> DisclosurePlan:
    return DisclosurePlan(
        plan_id=PLAN_ID,
        owner_scope_id=OWNER_ID,
        project_id=PROJECT_ID,
        runtime_id="openai.responses",
        provider_id="openai",
        approval_receipt_id=RECEIPT_ID,
        approved_at=datetime(2026, 12, 19, tzinfo=timezone.utc),
        records=records or [record_context()],
    )


def test_broker_materializes_only_approved_records() -> None:
    requested = []

    def load(context: RecordContext) -> bytes:
        requested.append(context.record_id)
        return b"approved plaintext"

    disclosure = DisclosureBroker(AllowAuthorizer()).materialize(plan(), load)

    assert requested == [RECORD_ID]
    assert disclosure.records[0].plaintext == b"approved plaintext"
    assert "approved plaintext" not in repr(disclosure)


def test_authorization_happens_before_any_record_is_loaded() -> None:
    loaded = False

    def load(context: RecordContext) -> bytes:
        nonlocal loaded
        loaded = True
        return b"must not load"

    with pytest.raises(DisclosureNotAuthorized):
        DisclosureBroker(DenyAuthorizer()).materialize(plan(), load)

    assert loaded is False


def test_cross_project_disclosure_plan_is_rejected() -> None:
    with pytest.raises(ValidationError, match="another project"):
        plan([record_context(OTHER_PROJECT_ID)])


def test_disclosure_byte_limit_fails_closed() -> None:
    def load(context: RecordContext) -> bytes:
        return b"x" * (MAX_DISCLOSURE_BYTES + 1)

    with pytest.raises(DisclosureLimitExceeded, match="byte limit"):
        DisclosureBroker(AllowAuthorizer()).materialize(plan(), load)
