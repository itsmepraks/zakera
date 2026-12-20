"""Content-free security audit events safe for durable logs."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .canonical import canonical_json_bytes
from .envelope import OPAQUE_ID_PATTERN


class SecurityEventCategory(str, Enum):
    SESSION_ISSUED = "session_issued"
    SESSION_REVOKED = "session_revoked"
    RECORD_ENCRYPTED = "record_encrypted"
    RECORD_DECRYPTION_FAILED = "record_decryption_failed"
    INTEGRITY_VERIFICATION_FAILED = "integrity_verification_failed"
    DISCLOSURE_AUTHORIZED = "disclosure_authorized"
    DISCLOSURE_DENIED = "disclosure_denied"
    ACTION_AUTHORIZED = "action_authorized"
    ACTION_DENIED = "action_denied"
    EXPORT_CREATED = "export_created"
    EXPORT_DECRYPTION_FAILED = "export_decryption_failed"


class SecurityEventOutcome(str, Enum):
    SUCCEEDED = "succeeded"
    DENIED = "denied"
    FAILED = "failed"


class SafeSecurityEvent(BaseModel):
    """Allowlisted metadata only; arbitrary messages and details are forbidden."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(pattern=OPAQUE_ID_PATTERN)
    category: SecurityEventCategory
    outcome: SecurityEventOutcome
    occurred_at: AwareDatetime
    owner_scope_id: Optional[str] = Field(default=None, pattern=OPAQUE_ID_PATTERN)
    project_id: Optional[str] = Field(default=None, pattern=OPAQUE_ID_PATTERN)
    correlation_id: Optional[str] = Field(default=None, pattern=OPAQUE_ID_PATTERN)

    def to_log_line(self) -> str:
        """Return canonical JSON without accepting protected content fields."""

        return canonical_json_bytes(self.model_dump(mode="json")).decode("utf-8")
