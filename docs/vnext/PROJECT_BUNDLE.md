# Portable Project Bundle v1alpha1

The project bundle is Zakera's first executable vNext contract. It preserves enough normalized project and run state to inspect work without the runtime that performed it.

> **Security status:** this contract represents validated plaintext. It is not encrypted, signed, or tamper-proof by itself. The isolated vNext package now provides authenticated encrypted-record storage and passphrase-protected export primitives, but callers must deliberately use them and production key custody is still pending.

The canonical Python contract is [`src/vnext/contracts/project_bundle.py`](../../src/vnext/contracts/project_bundle.py). It uses Pydantic so applications can validate JSON input and emit JSON Schema with `ProjectBundle.model_json_schema()`.

## Included in v1alpha1

- project identity and goal;
- outcome requests and completion criteria;
- normalized runs, runtime descriptors, and ordered public events;
- evidence references and evidence-backed claims;
- accepted project decisions;
- artifact metadata and content hashes; and
- reviewable memory proposals.

## Excluded from v1alpha1

- prompts, hidden reasoning, credentials, and environment values;
- native runtime payloads or tool-call objects;
- artifact file contents, which travel beside the manifest;
- action approvals and receipts, which will be added with the M4 action contract; and
- a persistence or database representation.

## Invariants

- Unknown fields are rejected so runtime-specific data cannot silently become portable state.
- All references resolve inside the bundle.
- Identifiers are unique within each record type.
- Terminal runs have a finish time; active runs do not.
- Public run-event sequences are contiguous and start at one.
- Artifact paths remain relative to the exported bundle.
- Artifact and captured-evidence hashes use lowercase SHA-256 hex.

`v1alpha1` is intentionally unstable. A breaking change creates a new schema version; importers must never guess how to reinterpret an unknown version.

