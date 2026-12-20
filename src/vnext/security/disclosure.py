"""Owner-authorized, bounded plaintext disclosure to agent runtimes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol, Tuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .envelope import OPAQUE_ID_PATTERN, TYPE_VERSION_PATTERN, RecordContext


MAX_DISCLOSURE_RECORDS = 64
MAX_DISCLOSURE_BYTES = 32 * 1024 * 1024


class DisclosureError(Exception):
    """Base class for runtime-disclosure boundary failures."""


class DisclosureNotAuthorized(DisclosureError):
    """Raised when an owner approval cannot be validated."""


class DisclosureLimitExceeded(DisclosureError):
    """Raised before excessive plaintext is returned to a runtime."""


class DisclosurePlan(BaseModel):
    """Immutable record of exactly what one runtime may receive."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plan_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    owner_scope_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    project_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    runtime_id: str = Field(pattern=TYPE_VERSION_PATTERN)
    provider_id: str = Field(pattern=TYPE_VERSION_PATTERN)
    approval_receipt_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    approved_at: AwareDatetime
    records: Tuple[RecordContext, ...] = Field(
        min_length=1,
        max_length=MAX_DISCLOSURE_RECORDS,
    )

    @model_validator(mode="after")
    def validate_record_scope(self) -> "DisclosurePlan":
        identities = set()
        for context in self.records:
            if context.owner_scope_id != self.owner_scope_id:
                raise ValueError("disclosure record belongs to another owner scope")
            if context.project_id != self.project_id:
                raise ValueError("disclosure record belongs to another project")
            identity = (context.record_type, context.record_id)
            if identity in identities:
                raise ValueError("disclosure plan contains duplicate records")
            identities.add(identity)
        return self


class DisclosureAuthorizer(Protocol):
    """Validate an approval receipt without exposing credentials or signing keys."""

    def authorize(self, plan: DisclosurePlan) -> None:
        """Raise DisclosureNotAuthorized unless the receipt approves this exact plan."""


@dataclass(frozen=True)
class DisclosedRecord:
    """Ephemeral plaintext record passed to a runtime adapter."""

    context: RecordContext
    plaintext: bytes = field(repr=False)


@dataclass(frozen=True)
class RuntimeDisclosure:
    """Ephemeral, non-serializable package for one approved runtime invocation."""

    plan_id: str
    runtime_id: str
    provider_id: str
    records: tuple[DisclosedRecord, ...] = field(repr=False)


class DisclosureBroker:
    """Materialize only the protected records named by an authorized plan."""

    def __init__(self, authorizer: DisclosureAuthorizer) -> None:
        self._authorizer = authorizer

    def materialize(
        self,
        plan: DisclosurePlan,
        load_record: Callable[[RecordContext], bytes],
    ) -> RuntimeDisclosure:
        self._authorizer.authorize(plan)
        total_bytes = 0
        disclosed = []
        for context in plan.records:
            plaintext = load_record(context)
            if not isinstance(plaintext, bytes):
                raise DisclosureError("runtime disclosure loader must return bytes")
            total_bytes += len(plaintext)
            if total_bytes > MAX_DISCLOSURE_BYTES:
                raise DisclosureLimitExceeded("runtime disclosure exceeds the byte limit")
            disclosed.append(DisclosedRecord(context=context, plaintext=plaintext))
        return RuntimeDisclosure(
            plan_id=plan.plan_id,
            runtime_id=plan.runtime_id,
            provider_id=plan.provider_id,
            records=tuple(disclosed),
        )
