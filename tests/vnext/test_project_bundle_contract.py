from copy import deepcopy
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.vnext.contracts.project_bundle import ProjectBundle


NOW = datetime(2026, 12, 19, 15, 0, tzinfo=timezone.utc)
SHA256 = "a" * 64


def valid_bundle() -> dict:
    return {
        "schema_version": "zakera.project-bundle/v1alpha1",
        "exported_at": NOW.isoformat(),
        "project": {
            "id": "project-zakera",
            "title": "Zakera",
            "goal": "Keep agent-assisted project work portable and reviewable.",
            "created_at": NOW.isoformat(),
            "updated_at": NOW.isoformat(),
        },
        "outcomes": [
            {
                "id": "outcome-1",
                "request": "Define the portable project boundary.",
                "completion_criteria": ["The project remains inspectable without its runtime."],
                "status": "completed",
                "created_at": NOW.isoformat(),
            }
        ],
        "runs": [
            {
                "id": "run-1",
                "outcome_id": "outcome-1",
                "status": "completed",
                "runtime": {
                    "adapter_id": "deterministic-test",
                    "adapter_version": "1.0.0",
                    "runtime_id": "fixture",
                    "runtime_version": "1.0.0",
                    "model_id": None,
                    "capabilities": ["read", "draft"],
                    "native_session_id": "diagnostic-only",
                },
                "started_at": NOW.isoformat(),
                "finished_at": NOW.isoformat(),
                "events": [
                    {
                        "sequence": 1,
                        "event_type": "run.started",
                        "occurred_at": NOW.isoformat(),
                        "summary": "The bounded project run started.",
                        "runtime_event_id": None,
                    },
                    {
                        "sequence": 2,
                        "event_type": "run.completed",
                        "occurred_at": NOW.isoformat(),
                        "summary": "The project record passed validation.",
                        "runtime_event_id": None,
                    },
                ],
                "claim_ids": ["claim-1"],
                "decision_ids": ["decision-1"],
                "artifact_ids": ["artifact-1"],
            }
        ],
        "evidence": [
            {
                "id": "evidence-1",
                "source_type": "repository_file",
                "uri": "repo://docs/vnext/ADR-001-project-continuity-boundary.md",
                "title": "Project continuity boundary",
                "captured_at": NOW.isoformat(),
                "content_sha256": SHA256,
            }
        ],
        "claims": [
            {
                "id": "claim-1",
                "run_id": "run-1",
                "statement": "Zakera owns the portable project record.",
                "status": "supported",
                "evidence_ids": ["evidence-1"],
                "created_at": NOW.isoformat(),
            }
        ],
        "decisions": [
            {
                "id": "decision-1",
                "run_id": "run-1",
                "summary": "Keep execution runtimes replaceable.",
                "rationale": "Project continuity must not depend on one native session.",
                "claim_ids": ["claim-1"],
                "evidence_ids": ["evidence-1"],
                "decided_at": NOW.isoformat(),
            }
        ],
        "artifacts": [
            {
                "id": "artifact-1",
                "run_id": "run-1",
                "relative_path": "artifacts/decision.md",
                "media_type": "text/markdown",
                "content_sha256": SHA256,
                "created_at": NOW.isoformat(),
            }
        ],
        "memory_proposals": [
            {
                "id": "memory-1",
                "run_id": "run-1",
                "scope": "project",
                "content": "Zakera treats runtimes as replaceable adapters.",
                "reason": "Preserve the accepted architecture boundary.",
                "status": "accepted",
                "proposed_at": NOW.isoformat(),
            }
        ],
    }


def test_valid_bundle_round_trips_as_json() -> None:
    bundle = ProjectBundle.model_validate(valid_bundle())

    exported = bundle.model_dump(mode="json")
    reparsed = ProjectBundle.model_validate(exported)

    assert reparsed == bundle
    assert reparsed.runs[0].runtime.native_session_id == "diagnostic-only"


def test_rejects_unresolved_cross_record_reference() -> None:
    data = valid_bundle()
    data["claims"][0]["evidence_ids"] = ["missing-evidence"]

    with pytest.raises(ValidationError, match="unresolved claim evidence reference"):
        ProjectBundle.model_validate(data)


def test_rejects_runtime_specific_fields() -> None:
    data = valid_bundle()
    data["runs"][0]["runtime"]["openclaw_payload"] = {"private": "state"}

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ProjectBundle.model_validate(data)


@pytest.mark.parametrize("status", ["completed", "failed", "canceled", "interrupted"])
def test_terminal_run_requires_finish_time(status: str) -> None:
    data = valid_bundle()
    data["runs"][0]["status"] = status
    data["runs"][0]["finished_at"] = None

    with pytest.raises(ValidationError, match="terminal runs require finished_at"):
        ProjectBundle.model_validate(data)


def test_rejects_non_contiguous_public_event_sequence() -> None:
    data = valid_bundle()
    data["runs"][0]["events"][1]["sequence"] = 3

    with pytest.raises(ValidationError, match="event sequences must be contiguous"):
        ProjectBundle.model_validate(data)


def test_rejects_artifact_path_escape() -> None:
    data = valid_bundle()
    data["artifacts"][0]["relative_path"] = "../outside.txt"

    with pytest.raises(ValidationError, match="artifact paths must remain inside"):
        ProjectBundle.model_validate(data)


def test_rejects_cross_run_output_reference() -> None:
    data = valid_bundle()
    second_run = deepcopy(data["runs"][0])
    second_run["id"] = "run-2"
    second_run["claim_ids"] = ["claim-1"]
    second_run["decision_ids"] = []
    second_run["artifact_ids"] = []
    data["runs"].append(second_run)

    with pytest.raises(ValidationError, match="run claim reference belongs to a different run"):
        ProjectBundle.model_validate(data)


def test_rejects_naive_timestamps() -> None:
    data = valid_bundle()
    data["exported_at"] = "2026-12-19T15:00:00"

    with pytest.raises(ValidationError, match="timezone"):
        ProjectBundle.model_validate(data)


def test_rejects_duplicate_ids() -> None:
    data = valid_bundle()
    data["outcomes"].append(deepcopy(data["outcomes"][0]))

    with pytest.raises(ValidationError, match="outcome ids must be unique"):
        ProjectBundle.model_validate(data)


def test_json_schema_exposes_version_and_forbids_unknown_fields() -> None:
    schema = ProjectBundle.model_json_schema()

    assert schema["properties"]["schema_version"]["const"] == (
        "zakera.project-bundle/v1alpha1"
    )
    assert schema["additionalProperties"] is False

