"""Versioned, runtime-independent project bundle contract.

This is deliberately a data contract, not a persistence model. Runtime adapters may
produce these records, but native runtime objects must not leak into the bundle.
"""

from __future__ import annotations

from enum import Enum
from pathlib import PurePosixPath
from typing import Dict, List, Literal, Optional, Set

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class ContractModel(BaseModel):
    """Forbid accidental runtime-specific fields in portable records."""

    model_config = ConfigDict(extra="forbid")


class OutcomeStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELED = "canceled"


class RunStatus(str, Enum):
    QUEUED = "queued"
    PLANNING = "planning"
    WORKING = "working"
    AWAITING_APPROVAL = "awaiting_approval"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    COMPLETED_WITH_GAPS = "completed_with_gaps"
    FAILED = "failed"
    CANCELED = "canceled"
    INTERRUPTED = "interrupted"


class ClaimStatus(str, Enum):
    PROPOSED = "proposed"
    SUPPORTED = "supported"
    DISPUTED = "disputed"
    SUPERSEDED = "superseded"


class MemoryProposalStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    EDITED = "edited"
    REJECTED = "rejected"


class ProjectRecord(ContractModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    goal: str = Field(min_length=1)
    created_at: AwareDatetime
    updated_at: AwareDatetime


class OutcomeRequest(ContractModel):
    id: str = Field(min_length=1)
    request: str = Field(min_length=1)
    completion_criteria: List[str] = Field(min_length=1)
    status: OutcomeStatus
    created_at: AwareDatetime


class RuntimeDescriptor(ContractModel):
    adapter_id: str = Field(min_length=1)
    adapter_version: str = Field(min_length=1)
    runtime_id: str = Field(min_length=1)
    runtime_version: Optional[str] = None
    model_id: Optional[str] = None
    capabilities: List[str] = Field(default_factory=list)
    native_session_id: Optional[str] = None


class RunEvent(ContractModel):
    sequence: int = Field(ge=1)
    event_type: str = Field(min_length=1)
    occurred_at: AwareDatetime
    summary: str = Field(min_length=1)
    runtime_event_id: Optional[str] = None


TERMINAL_RUN_STATUSES: Set[RunStatus] = {
    RunStatus.COMPLETED,
    RunStatus.COMPLETED_WITH_GAPS,
    RunStatus.FAILED,
    RunStatus.CANCELED,
    RunStatus.INTERRUPTED,
}


class RunRecord(ContractModel):
    id: str = Field(min_length=1)
    outcome_id: str = Field(min_length=1)
    status: RunStatus
    runtime: RuntimeDescriptor
    started_at: AwareDatetime
    finished_at: Optional[AwareDatetime] = None
    events: List[RunEvent] = Field(default_factory=list)
    claim_ids: List[str] = Field(default_factory=list)
    decision_ids: List[str] = Field(default_factory=list)
    artifact_ids: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_terminal_state(self) -> "RunRecord":
        if self.status in TERMINAL_RUN_STATUSES and self.finished_at is None:
            raise ValueError("terminal runs require finished_at")
        if self.status not in TERMINAL_RUN_STATUSES and self.finished_at is not None:
            raise ValueError("non-terminal runs cannot set finished_at")
        sequences = [event.sequence for event in self.events]
        if sequences != list(range(1, len(sequences) + 1)):
            raise ValueError("run event sequences must be contiguous and start at 1")
        return self


class EvidenceReference(ContractModel):
    id: str = Field(min_length=1)
    source_type: str = Field(min_length=1)
    uri: str = Field(min_length=1)
    title: str = Field(min_length=1)
    captured_at: AwareDatetime
    content_sha256: Optional[str] = Field(default=None, pattern="^[0-9a-f]{64}$")


class Claim(ContractModel):
    id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    status: ClaimStatus
    evidence_ids: List[str] = Field(default_factory=list)
    created_at: AwareDatetime


class DecisionRecord(ContractModel):
    id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    claim_ids: List[str] = Field(default_factory=list)
    evidence_ids: List[str] = Field(default_factory=list)
    decided_at: AwareDatetime


class ArtifactRecord(ContractModel):
    id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    relative_path: str = Field(min_length=1)
    media_type: str = Field(min_length=1)
    content_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_relative_path(self) -> "ArtifactRecord":
        path = PurePosixPath(self.relative_path)
        has_drive_prefix = bool(path.parts and ":" in path.parts[0])
        if (
            "\\" in self.relative_path
            or path.is_absolute()
            or ".." in path.parts
            or has_drive_prefix
        ):
            raise ValueError("artifact paths must remain inside the portable bundle")
        return self


class MemoryProposal(ContractModel):
    id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    scope: Literal["owner", "project"]
    content: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    status: MemoryProposalStatus
    proposed_at: AwareDatetime


class ProjectBundle(ContractModel):
    """Portable project state that can be interpreted without a native session."""

    schema_version: Literal["zakera.project-bundle/v1alpha1"]
    exported_at: AwareDatetime
    project: ProjectRecord
    outcomes: List[OutcomeRequest] = Field(default_factory=list)
    runs: List[RunRecord] = Field(default_factory=list)
    evidence: List[EvidenceReference] = Field(default_factory=list)
    claims: List[Claim] = Field(default_factory=list)
    decisions: List[DecisionRecord] = Field(default_factory=list)
    artifacts: List[ArtifactRecord] = Field(default_factory=list)
    memory_proposals: List[MemoryProposal] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_references(self) -> "ProjectBundle":
        collections: Dict[str, List[ContractModel]] = {
            "outcome": self.outcomes,
            "run": self.runs,
            "evidence": self.evidence,
            "claim": self.claims,
            "decision": self.decisions,
            "artifact": self.artifacts,
            "memory proposal": self.memory_proposals,
        }
        ids: Dict[str, Set[str]] = {}
        for label, records in collections.items():
            values = [record.id for record in records]
            if len(values) != len(set(values)):
                raise ValueError(f"{label} ids must be unique")
            ids[label] = set(values)

        for run in self.runs:
            self._require_reference(run.outcome_id, ids["outcome"], "run outcome")
            self._require_references(run.claim_ids, ids["claim"], "run claim")
            self._require_references(run.decision_ids, ids["decision"], "run decision")
            self._require_references(run.artifact_ids, ids["artifact"], "run artifact")

        claim_runs = {claim.id: claim.run_id for claim in self.claims}
        decision_runs = {decision.id: decision.run_id for decision in self.decisions}
        artifact_runs = {artifact.id: artifact.run_id for artifact in self.artifacts}
        for run in self.runs:
            self._require_owned_references(run.claim_ids, claim_runs, run.id, "run claim")
            self._require_owned_references(
                run.decision_ids, decision_runs, run.id, "run decision"
            )
            self._require_owned_references(
                run.artifact_ids, artifact_runs, run.id, "run artifact"
            )

        for claim in self.claims:
            self._require_reference(claim.run_id, ids["run"], "claim run")
            self._require_references(claim.evidence_ids, ids["evidence"], "claim evidence")

        for decision in self.decisions:
            self._require_reference(decision.run_id, ids["run"], "decision run")
            self._require_references(decision.claim_ids, ids["claim"], "decision claim")
            self._require_references(
                decision.evidence_ids, ids["evidence"], "decision evidence"
            )

        for artifact in self.artifacts:
            self._require_reference(artifact.run_id, ids["run"], "artifact run")

        for proposal in self.memory_proposals:
            self._require_reference(proposal.run_id, ids["run"], "memory proposal run")

        return self

    @staticmethod
    def _require_reference(value: str, known: Set[str], label: str) -> None:
        if value not in known:
            raise ValueError(f"unresolved {label} reference: {value}")

    @classmethod
    def _require_references(cls, values: List[str], known: Set[str], label: str) -> None:
        for value in values:
            cls._require_reference(value, known, label)

    @staticmethod
    def _require_owned_references(
        values: List[str], owners: Dict[str, str], expected_owner: str, label: str
    ) -> None:
        for value in values:
            if owners[value] != expected_owner:
                raise ValueError(f"{label} reference belongs to a different run: {value}")

