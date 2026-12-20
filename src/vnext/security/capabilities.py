"""Deny-by-default capability authorization for vNext runtime actions."""

from __future__ import annotations

from enum import Enum
from threading import Lock
from typing import Dict, FrozenSet, Optional, Protocol, Set

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .envelope import OPAQUE_ID_PATTERN, TYPE_VERSION_PATTERN


class Capability(str, Enum):
    READ_APPROVED_CONTEXT = "read_approved_context"
    WRITE_PROJECT_RECORD = "write_project_record"
    CREATE_ARTIFACT = "create_artifact"
    CALL_APPROVED_PROVIDER = "call_approved_provider"


APPROVAL_REQUIRED = frozenset(
    {
        Capability.WRITE_PROJECT_RECORD,
        Capability.CREATE_ARTIFACT,
        Capability.CALL_APPROVED_PROVIDER,
    }
)


class CapabilityDenied(Exception):
    """Raised before an unknown or unapproved runtime action can execute."""


class ActionRequest(BaseModel):
    """Canonical description of an action before side effects occur."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    request_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    owner_scope_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    tool_id: str = Field(pattern=TYPE_VERSION_PATTERN)
    capability: Capability
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ActionApproval(BaseModel):
    """Owner approval bound to the exact canonical action digest."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    approval_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    request_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    owner_scope_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    tool_id: str = Field(pattern=TYPE_VERSION_PATTERN)
    capability: Capability
    input_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved_at: AwareDatetime
    expires_at: AwareDatetime

    @model_validator(mode="after")
    def validate_window(self) -> "ActionApproval":
        if self.expires_at <= self.approved_at:
            raise ValueError("action approval must expire after it is approved")
        return self


class ApprovalVerifier(Protocol):
    """Authenticate an owner approval receipt before policy evaluation."""

    def verify(self, approval: ActionApproval) -> None:
        """Raise CapabilityDenied unless the receipt came from the trusted owner path."""


class CapabilityPolicy:
    """Authorize only configured tool/capability pairs and exact approvals."""

    def __init__(
        self,
        allowlist: Dict[str, FrozenSet[Capability]],
        approval_verifier: ApprovalVerifier,
    ) -> None:
        self._allowlist = dict(allowlist)
        self._approval_verifier = approval_verifier
        self._consumed_approvals: Set[str] = set()
        self._approval_lock = Lock()

    def authorize(
        self,
        request: ActionRequest,
        now: AwareDatetime,
        approval: Optional[ActionApproval] = None,
    ) -> None:
        allowed = self._allowlist.get(request.tool_id, frozenset())
        if request.capability not in allowed:
            raise CapabilityDenied("tool capability is not allowed")
        if request.capability not in APPROVAL_REQUIRED:
            return
        if approval is None:
            raise CapabilityDenied("owner approval is required")
        self._approval_verifier.verify(approval)
        expected = (
            request.request_id,
            request.owner_scope_id,
            request.project_id,
            request.tool_id,
            request.capability,
            request.input_sha256,
        )
        actual = (
            approval.request_id,
            approval.owner_scope_id,
            approval.project_id,
            approval.tool_id,
            approval.capability,
            approval.input_sha256,
        )
        if actual != expected:
            raise CapabilityDenied("owner approval does not match the action")
        if now < approval.approved_at or now >= approval.expires_at:
            raise CapabilityDenied("owner approval is not active")
        with self._approval_lock:
            if approval.approval_id in self._consumed_approvals:
                raise CapabilityDenied("owner approval has already been used")
            self._consumed_approvals.add(approval.approval_id)
