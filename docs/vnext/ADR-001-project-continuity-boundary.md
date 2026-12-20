# ADR-001: Zakera Owns Project Continuity, Not the Agent Runtime

- **Status:** Accepted
- **Date:** 2026-12-19
- **Decision owners:** Zakera maintainers

## Context

Zakera's earlier direction described an owner-controlled personal-agent framework with persistent memory, tools, approvals, observable work, and replaceable models. Those remain useful requirements, but they no longer form a distinct product boundary. Current personal-agent systems and agent SDKs already provide combinations of local execution, channels, memory, permission modes, tool loops, model-specific harnesses, and runtime state.

Building another complete runtime would put Zakera in direct competition with larger projects while coupling its durable state to an execution loop that will change as models and harnesses improve.

A blackboard or shared agent workspace does not solve this problem by itself. It coordinates workers during execution. Zakera needs to preserve the owner's durable understanding of a project before, during, and after any particular execution runtime.

## Decision

Zakera is an owner-governed **project continuity and evidence layer** above replaceable agent runtimes.

Zakera owns the canonical project record:

- project identity, outcome, constraints, and completion criteria;
- approved context references and immutable run snapshots;
- normalized run, step, and terminal-state events;
- claims, evidence, verification results, and freshness metadata;
- decisions, open questions, and unresolved conflicts;
- versioned artifacts and their provenance;
- proposed and accepted memory changes;
- action intents, approvals, and immutable receipts;
- runtime identity and configuration provenance; and
- portable export and import.

An agent runtime owns:

- model inference and provider-specific request handling;
- its internal reasoning or tool-use loop;
- native session transport, compaction, and ephemeral scratch state;
- runtime-specific tool implementations; and
- provider-specific retries and streaming details.

Runtime-specific objects are evidence about execution, not Zakera's source of truth. An adapter must translate supported runtime behavior into Zakera contracts. Runtime session identifiers may be stored for diagnostics and resumption, but no durable project object may require a native session to be interpreted.

## Boundary

```text
Owner
  -> Zakera project record
       -> outcome, plan, evidence, decisions, artifacts
       -> memory proposals, approvals, receipts
       -> export, replay, comparison, recovery
         -> runtime adapter
              -> OpenClaw or another supported runtime
                   -> models, tools, and native sessions
```

The first adapter candidate is OpenClaw because it already provides a broad personal-agent execution surface. This is an integration hypothesis, not a core dependency. A focused spike must prove that Zakera can:

1. start one bounded project run;
2. translate progress and terminal outcomes without leaking native types into the domain;
3. cancel or honestly mark interruption;
4. persist evidence and artifacts independently of the native session; and
5. export a record that remains understandable with the runtime unavailable.

## Required contracts

The isolated vNext foundation must define these contracts before adding broad execution features:

- `ProjectRecord`
- `OutcomeRequest`
- `ContextSnapshot`
- `RunRecord` and normalized `RunEvent`
- `Claim` and `EvidenceReference`
- `DecisionRecord`
- `ArtifactRecord`
- `MemoryProposal` and accepted `MemoryRecord`
- `ActionIntent`, `ApprovalDecision`, and `ActionReceipt`
- `RuntimeDescriptor` and `RuntimeAdapter`
- `ProjectBundle` export manifest

Every durable object must have a stable identifier, schema version, timestamps, provenance, and an owner or project scope. References must be explicit; a prose transcript is not an acceptable substitute for structured relationships.

## MVP acceptance test

Zakera's boundary is proven only when one project can:

1. run through one supported runtime;
2. preserve its outcome, evidence, decisions, artifacts, and reviewed memory outside the native session;
3. export that state in a documented format;
4. be inspected with the runtime unavailable; and
5. continue through a second adapter or a deterministic test adapter without rewriting the project record.

The second adapter may initially be deterministic and local. The purpose is to prove the boundary, not provider breadth.

## Consequences

### Positive

- Model and harness improvements can be adopted without migrating the project domain.
- Zakera can integrate with mature execution systems instead of rebuilding their channel and tool ecosystems.
- Project history becomes inspectable, comparable, exportable, and testable.
- Evaluation can compare runtimes against the same outcome and project snapshot.

### Costs

- Runtime adapters need explicit capability negotiation and event translation.
- Some native runtime behavior cannot be represented and must remain diagnostic metadata.
- Portability claims require contract tests against exports, not merely interface abstractions.
- Zakera must avoid duplicating runtime permissions while still enforcing its own durable-state and external-action policies.

## Rejected alternatives

### Build a complete general-purpose personal-agent runtime

Rejected because it duplicates rapidly improving projects and makes breadth, rather than trusted project continuity, the competitive requirement.

### Make a multi-agent blackboard the core product

Rejected for the MVP. Shared coordination state may later be a runtime implementation detail, but it does not by itself provide owner governance, evidence quality, portability, or recovery.

### Store only transcripts plus vector memory

Rejected because transcripts do not provide stable project semantics, reviewable state transitions, or portable relationships among claims, evidence, decisions, and artifacts.

### Couple the project model to OpenClaw

Rejected because OpenClaw is an adapter candidate, not Zakera's canonical data model. The portable project record must remain useful when that adapter is absent.
