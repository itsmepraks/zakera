from datetime import datetime, timedelta, timezone

import pytest

from src.vnext.security.capabilities import (
    ActionApproval,
    ActionRequest,
    Capability,
    CapabilityDenied,
    CapabilityPolicy,
)


OWNER_ID = "22222222-2222-4222-8222-222222222222"
PROJECT_ID = "33333333-3333-4333-8333-333333333333"
REQUEST_ID = "77777777-7777-4777-8777-777777777777"
APPROVAL_ID = "88888888-8888-4888-8888-888888888888"
NOW = datetime(2026, 12, 19, 20, 0, tzinfo=timezone.utc)
DIGEST = "a" * 64


class AllowVerifier:
    def verify(self, approval: ActionApproval) -> None:
        return None


def request(capability: Capability, tool_id: str = "project.writer") -> ActionRequest:
    return ActionRequest(
        request_id=REQUEST_ID,
        owner_scope_id=OWNER_ID,
        project_id=PROJECT_ID,
        tool_id=tool_id,
        capability=capability,
        input_sha256=DIGEST,
    )


def approval(action: ActionRequest) -> ActionApproval:
    return ActionApproval(
        approval_id=APPROVAL_ID,
        request_id=action.request_id,
        owner_scope_id=action.owner_scope_id,
        project_id=action.project_id,
        tool_id=action.tool_id,
        capability=action.capability,
        input_sha256=action.input_sha256,
        approved_at=NOW - timedelta(seconds=1),
        expires_at=NOW + timedelta(minutes=5),
    )


def policy() -> CapabilityPolicy:
    return CapabilityPolicy(
        {
            "project.reader": frozenset({Capability.READ_APPROVED_CONTEXT}),
            "project.writer": frozenset({Capability.WRITE_PROJECT_RECORD}),
        },
        AllowVerifier(),
    )


def test_unknown_tool_and_unlisted_capability_are_denied() -> None:
    with pytest.raises(CapabilityDenied, match="not allowed"):
        policy().authorize(request(Capability.READ_APPROVED_CONTEXT, "unknown.tool"), NOW)
    with pytest.raises(CapabilityDenied, match="not allowed"):
        policy().authorize(request(Capability.CREATE_ARTIFACT), NOW)


def test_read_of_approved_context_does_not_require_action_approval() -> None:
    action = request(Capability.READ_APPROVED_CONTEXT, "project.reader")

    policy().authorize(action, NOW)


def test_mutation_requires_exact_active_approval() -> None:
    action = request(Capability.WRITE_PROJECT_RECORD)

    with pytest.raises(CapabilityDenied, match="required"):
        policy().authorize(action, NOW)

    policy().authorize(action, NOW, approval(action))


def test_changed_action_and_expired_approval_are_denied() -> None:
    action = request(Capability.WRITE_PROJECT_RECORD)
    changed = approval(action).model_copy(update={"input_sha256": "b" * 64})
    expired = approval(action).model_copy(update={"expires_at": NOW})

    with pytest.raises(CapabilityDenied, match="does not match"):
        policy().authorize(action, NOW, changed)
    with pytest.raises(CapabilityDenied, match="not active"):
        policy().authorize(action, NOW, expired)


def test_action_approval_cannot_be_replayed() -> None:
    action = request(Capability.WRITE_PROJECT_RECORD)
    receipt = approval(action)
    gate = policy()

    gate.authorize(action, NOW, receipt)
    with pytest.raises(CapabilityDenied, match="already been used"):
        gate.authorize(action, NOW, receipt)
