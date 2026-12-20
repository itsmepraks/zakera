# Zakera

> **Project status: pre-alpha redesign.** Zakera contains an older FastAPI and Next.js prototype plus an isolated, tested vNext security foundation. The end-to-end product is not implemented and the repository is not ready for production use.

**An open-source project continuity and governance layer for personal agents.**

Zakera is being redesigned so one owner can preserve and govern long-running project work across replaceable agent runtimes. Instead of treating chats or a particular agent session as the source of truth, Zakera will keep a portable record of outcomes, constraints, plans, evidence, decisions, artifacts, approvals, and reviewed memory. Give an agent an outcome; Zakera should make the resulting work understandable, reviewable, and recoverable even if the underlying model or runtime changes.

Zakera is framework software, not a hosted Zakera service. The maintainers are building open project-state contracts, a reference implementation, runtime adapters, and documentation; each user will own and operate their instance. The goal is not maximum autonomy or another universal assistant. The goal is **trusted continuity**: portable project work over time, with visible evidence and exact control over what becomes durable or changes outside the project.

## Why Zakera

Modern personal agents already provide local execution, tools, memory, channels, permissions, and model switching. Zakera will not try to reproduce that entire stack. It focuses on the durable project record above those runtimes. The following are design goals, not claims about the current legacy prototype:

- **Personal continuity** — projects, decisions, preferences, and open loops persist with the owner's knowledge.
- **Runtime portability** — project state can be exported, inspected, and continued without treating one model's session as canonical.
- **Evidence-backed state** — durable claims and decisions retain their sources, verification status, and freshness.
- **Real execution** — the agent can research, plan, draft, inspect, test, and prepare changes instead of only answering questions.
- **Inspectable work** — plans, sources, tool activity, artifacts, failures, and pending decisions remain visible.
- **Owner control** — access is explicit, memory is reviewable, and consequential actions require approval.
- **User-owned foundations** — local-first storage and replaceable models or tools are preferred where practical.
- **Reusable architecture** — the framework gives different owners the same safe boundaries without prescribing one personality or workflow.

Zakera's strongest idea is a versioned, owner-governed project record: agents may propose work and state changes, but only reviewed results become durable project truth.

## First product slice

The first complete workflow will be a **personal project run** for technical and creative work:

1. choose a project and describe an outcome;
2. load only the profile, project context, and sources allowed for that run;
3. create a reviewable plan with clear completion criteria;
4. perform read, analysis, drafting, and isolated workspace steps;
5. show progress, evidence, artifacts, blockers, and uncertainty;
6. ask for approval before any external write or difficult-to-reverse action; and
7. save a concise project update and proposed memory changes for review; and
8. export enough project state to inspect or continue the work with another supported runtime.

Early tasks may include researching a decision, understanding a repository, drafting documentation, planning a feature, preparing code changes in an isolated workspace, and maintaining a project brief. Broad life administration, unrestricted computer control, and autonomous external communication are later possibilities—not MVP promises.

## Inspiration

Zakera learns from several products without attempting to clone them:

| Project | What Zakera takes from it |
| --- | --- |
| [Muse](https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/) | A personal agent should understand long-term goals, continue useful work, and give the owner control over access. |
| [OpenClaw](https://github.com/openclaw/openclaw) | Personal-agent runtimes, channels, tools, and model harnesses should be reused through adapters rather than rebuilt inside Zakera. |
| [Instinct](https://instinct.com/) | The interface should feel natural and low-friction, and the agent should understand what the owner is working on. |
| [Devin](https://devin.ai/) | Longer tasks need a durable workspace, an explicit plan, observable progress, verification, and reviewable results. |

Zakera is an independent personal project and is not affiliated with these products or companies.

## Current reality

| Area | Current state |
| --- | --- |
| Legacy application | FastAPI backend and Next.js frontend are present |
| Conversations and model selection | Present in the legacy prototype |
| Run, step, event, and approval concepts | Present; retained as material to characterize |
| Unsafe code and unrestricted file tools | Disabled by default in the legacy prototype |
| Authenticated record encryption | Implemented as an isolated vNext primitive |
| Wrapped project encryption and integrity keys | Durable wrapped-key repository and fail-closed OS credential-store adapter implemented |
| Encrypted records, artifacts, backups, and imports | Implemented with rotation, staged restore, and crypto-deletion workflows |
| Tamper-evident history | HMAC chain plus Ed25519-signed OS-anchored checkpoints implemented |
| Runtime disclosure and capability policy | Contracts and negative tests implemented; no production adapter yet |
| Owner sessions and thin API | Encrypted bundle read/write slice implemented; owner-authentication bootstrap is pending |
| Personal profile and project context | Planned |
| Reviewable long-term memory | Planned |
| Durable background execution | Planned |
| Browser, desktop, messaging, or voice control | Not implemented |
| Secure execution sandbox | Fail-closed Docker adapter implemented; live conformance and independent review pending, execution disabled |
| Verified local installation | Planned; the legacy setup is not endorsed yet |
| Zakera-operated hosted service | Not planned; users own and operate their instances |

The repository also contains duplicated frontend surfaces, inconsistent database migrations, legacy dependency debt, and operations documents that have not been verified. File presence is not treated as proof that a feature works.

## Product principles

1. **One owner per instance, usable by anyone.** Build a reusable personal-project framework without turning it into a shared SaaS platform.
2. **Context is permissioned.** A run receives only the profile, project, source, and credential scopes it needs.
3. **Memory is reviewable.** The agent proposes durable memories; the owner can accept, edit, reject, or forget them.
4. **Read, draft, and act are different capabilities.** New tools receive no authority by default.
5. **Approval binds to the exact action.** Changing the target, arguments, or payload requires new approval.
6. **Work must be inspectable.** Progress, evidence, artifacts, failures, and uncertainty remain visible.
7. **Verification is part of execution.** A task is not complete because an agent says it is.
8. **Project state outlives the runtime.** Runtime-specific sessions and events are translated into Zakera-owned contracts.
9. **Small, reversible slices win.** Prove one end-to-end workflow before adding channels, agents, or infrastructure.

## Directional architecture

```text
Web interface
  -> thin application API
      -> project and run service
      -> reviewable memory service
      -> append-only event timeline
      -> policy and approval engine
      -> portable project record and export
      -> agent runtime adapter (OpenClaw or another supported runtime)
      -> typed tool gateway
      -> isolated workspace adapter
      -> local SQLite repositories
```

The current direction keeps Next.js and a thin FastAPI service, introduces a fresh database and migration history for vNext, and keeps the agent runtime behind an adapter. Zakera owns the project, evidence, decision, artifact, memory-review, approval, and receipt contracts; the selected runtime owns model inference and its internal execution loop. SQLite is the first local store. Zakera will not operate shared hosting.

See the [vNext product and delivery plan](docs/VNEXT_PLAN.md), the [project continuity boundary](docs/vnext/ADR-001-project-continuity-boundary.md), and the [verified repository status](docs/vnext/STATUS.md) for detailed boundaries and milestones.

Security is an explicit product boundary, not an “unhackable” claim. The [vNext security envelope](docs/vnext/ADR-002-security-envelope.md) defines application-level encryption, external key custody, tamper evidence, runtime disclosure controls, encrypted export, recovery, and failure-closed behavior. The isolated package now implements those foundation primitives and a thin encrypted API slice. Clean-machine recovery drills, owner-authentication bootstrap, live sandbox conformance, independent assessment, and end-to-end product integration remain required before any production-readiness claim. See the [security operations contract](docs/vnext/SECURITY_OPERATIONS.md).

## Roadmap

- **M0 — Truth and containment:** complete; the inherited system is documented, unsafe defaults are disabled, and CI is contained.
- **M1 — Characterize useful legacy behavior:** first run-control slice complete; remaining characterization must justify reuse.
- **M2 — Secure portable project foundation:** create the encrypted project record, external key-provider boundary, tamper-evident history, runtime adapter, disclosure, evidence, memory-review, policy, artifact, and export contracts without importing legacy state.
- **M3 — Portable project run:** execute one workflow through a supported runtime, then inspect and continue its exported record without relying on native session state.
- **M4 — Approved actions:** add narrowly scoped external writes with exact previews, approval receipts, and idempotency.
- **M5 — Continuity:** add restart-safe execution and opt-in background or proactive work only after recovery behavior is proven.

## Running the project

There is intentionally no endorsed quick start yet. The checked-in setup guides describe the legacy prototype and have not been revalidated from a clean checkout. Publishing commands that merely look plausible would be misleading.

A supported local setup will be added when it is exercised in CI and verified from a clean machine. Until then, treat documentation under [`docs/`](docs/README.md) as either current planning material or explicitly labeled legacy reference.

## Contributing

The highest-value work is currently:

- defining the personal profile, project context, and memory-review contracts;
- defining the portable project record and runtime event translation contract;
- adding black-box tests for run events, cancellation, approval, and artifact behavior;
- implementing the isolated vNext data model and migration baseline;
- building the first personal project run end to end; and
- removing misleading or unsafe legacy surfaces without broad rewrites.

Keep changes focused, reversible, and tied to a milestone acceptance gate. Do not add new providers, channels, multi-agent orchestration, or provider-specific deployment infrastructure to the core without a demonstrated framework need.

## License

MIT
