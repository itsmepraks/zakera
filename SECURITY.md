# Security Policy

## System and scope

Zakera is a pre-alpha, self-managed project continuity and evidence framework. The vNext security boundary covers the owner interface, API, project records, evidence, artifacts, memory, approvals, receipts, encrypted storage and exports, runtime adapters, tool gateway, and key-provider interface.

The legacy FastAPI and Next.js prototype is not inside that trusted boundary. Do not expose it to untrusted users or production credentials. Its disabled code-execution and unrestricted file-reading tools are not security sandboxes.

There is no supported production release, hosted Zakera service, or maintained release branch yet. Planned controls are not implemented controls. The [vNext security architecture](docs/vnext/ADR-002-security-envelope.md) and repository threat model govern new work.

## Threat model and trust boundaries

The initial supported deployment is one owner on one machine. The database, artifact directory, exports, backups, imported content, model output, runtime adapters, tool output, and network are untrusted. Agent runtimes and tools receive only scoped data and capabilities; they are not trusted with root keys, raw credentials, policy mutation, durable-memory decisions, or implicit external-write authority.

Zakera is designed to protect locked data from attackers who steal storage, reach an exposed API without a valid owner session, supply malicious content, compromise a runtime or tool within its granted authority, or tamper with stored records.

Application cryptography cannot guarantee confidentiality against an attacker with administrator control of the unlocked host, arbitrary access to Zakera process memory, or control of the operating-system key store. It also cannot retract plaintext intentionally sent to a model provider. Claims that Zakera is “unhackable” or secure against every attacker are prohibited.

## Security invariants

- Sensitive records, artifacts, exports, backups, and temporary durable state are encrypted before persistence using authenticated encryption.
- Root key-encryption and signing keys remain outside the database, repository, logs, ordinary environment variables, runtime adapters, and exports.
- Encryption keys and integrity keys are independent, versioned, rotatable, revocable, and recoverable only through an explicit owner-controlled process.
- Authenticated metadata binds ciphertext to its owner, project, record type, record identifier, schema version, and key version.
- Credentials, access tokens, recovery material, and root keys never enter model context, project records, artifacts, telemetry, or logs.
- Runtime, tool, source, and imported-bundle content is untrusted data and cannot grant authority, approve actions, select keys, or silently create durable memory.
- Durable events, approvals, and action receipts are append-only and tamper-evident using a key or signature anchored outside mutable storage.
- Imports are staged and fail closed on failed authentication, unsafe paths, unknown schema or encryption versions, resource-limit violations, or unresolved references.
- Every external action is bound to the exact reviewed owner, run, capability, target, normalized arguments, payload digest, relevant source revision, expiry, and idempotency key.
- Non-loopback traffic requires authenticated TLS. Localhost is not treated as authentication.
- Authorization, decryption, verification, or persistence failure leaves the previous valid state intact and grants no additional access.
- Deletion removes plaintext derivatives and retires the relevant data-encryption keys according to a documented backup-retention policy.
- No production-readiness or encryption claim is made without automated negative tests, key-rotation and recovery tests, dependency review, and an independent security assessment.

## Reporting a vulnerability

Please use [GitHub private vulnerability reporting](https://github.com/itsmepraks/zakera/security/advisories/new) when it is available for the repository. This keeps sensitive details out of public issues.

If private vulnerability reporting is unavailable, open a public issue containing only a request for a private reporting channel. Do not include exploit details, credentials, personal data, or other sensitive information in that issue.

Useful reports include:

- the affected commit or version;
- a concise description and potential impact;
- minimal reproduction steps;
- relevant configuration assumptions; and
- a suggested mitigation, if known.

Response timing depends on maintainer availability. Receipt, investigation, remediation, and disclosure timing will be communicated through the private report rather than guaranteed in advance.

## Reportable findings and severity context

Examples include:

- authentication or authorization bypasses;
- plaintext persistence or disclosure of protected project content;
- encryption, key-separation, nonce, signature, MAC, rotation, recovery, or deletion failures;
- credential, secret, or personal-data exposure;
- injection vulnerabilities;
- unsafe tool or workspace boundary escapes;
- approval, capability-policy, runtime-isolation, or import-validation bypasses;
- audit-history or action-receipt tampering that is not detected; and
- supply-chain issues with a concrete effect on Zakera users.

Ordinary bugs, feature requests, and questions can use regular GitHub issues.

## Known limitations and accepted boundaries

- Isolated vNext primitives now cover authenticated record encryption, OS-custodied root and signing keys, durable wrapped project keys, encrypted SQLite records and artifacts, verified backups and staged import, signed history checkpoints, rotation and crypto-deletion workflows, bounded disclosure, short-lived sessions, exact capability approval, content-free security audit events, and an authenticated encrypted-bundle API.
- Those primitives are not wired into the legacy application and do not constitute a supported secure deployment.
- Owner-authentication bootstrap, clean-machine recovery drills, multi-process checkpoint serialization, full product integration, and an independently assessed execution sandbox are not implemented.
- The Docker adapter is disabled and has not passed a live conformance run. Its presence is not a sandbox-security claim.
- The portable bundle contract itself is validated plaintext. It is protected only when a caller deliberately places its canonical bytes inside the encrypted store or passphrase-export envelope.
- Full-database or disk encryption may be used as defense in depth, but it does not replace application-level encryption and key separation.
- Multi-user, hosted, unrestricted execution, and autonomous external-write deployments are unsupported and require a new threat-model review.
- Denial of service remains possible for an attacker who can erase every local and backup copy.

## Supported versions

No version is currently supported for production use. Security fixes target the active development branch unless a future release policy states otherwise.
