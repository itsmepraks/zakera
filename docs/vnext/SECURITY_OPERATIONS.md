# vNext Security Operations

**Status:** pre-alpha operator contract
**Updated:** 2026-12-19

This document describes the order required by the isolated vNext security primitives. It is not a production deployment guide. The legacy application does not use these controls.

## Root keys and signing keys

Supported desktop deployments select a known operating-system credential backend directly. The current adapter accepts macOS Keychain, Windows Credential Locker, Linux Secret Service, or KWallet backends exposed by `keyring`. Unknown, null, plaintext, and chained backends fail closed.

Root encryption and signing keys are generated inside the trusted process and stored in the operating-system credential facility. They are not accepted through ordinary environment variables. Losing a root key makes its wrapped project keys unrecoverable unless the owner has a separate encrypted portable backup and its passphrase.

## Project-key rotation

Rotation uses this recoverable order:

1. Generate a new independent project encryption and integrity key set.
2. Wrap it with the current root key and persist it as inactive.
3. Re-encrypt database records in one SQLite transaction.
4. Stage every rotated artifact envelope before replacing current artifact files.
5. Activate the new project-key version only after both stores succeed.
6. Retain the old wrapped version until verification and the backup-retention window finish.

Database failure rolls back every record update. Artifact publication can be resumed after interruption because each envelope carries its key version and both old and new wrapped keys remain available. A multi-store rotation is not one atomic filesystem transaction; activation-last and retryability are the recovery controls.

## Backups and staged import

Portable backups contain an authenticated, validated project bundle protected with Argon2id and AES-256-GCM. Backup publication writes a temporary ciphertext file, verifies it through the complete decrypt-and-validate path, and then atomically replaces the destination.

Restore produces a `StagedProjectBundle`. Staging authenticates the export and validates every project-bundle invariant without changing canonical project state. A separate, reviewed merge operation is still required.

The recovery passphrase is not stored by Zakera. Losing both the live project keys and the backup passphrase is unrecoverable.

## Crypto-deletion

Crypto-deletion removes current encrypted database records and artifact envelopes before deleting every wrapped project key. Once the wrapped project keys are gone, retained ciphertext cannot be decrypted through the live instance.

Portable backups are deliberately not deleted by this operation. They may live on disconnected media and use a separate passphrase. The owner must apply their documented backup-retention policy before claiming complete erasure.

## Thin API boundary

The isolated vNext API currently exposes only status and encrypted project-bundle read/write operations. It requires a previously authenticated short-lived owner session; there is no login or session-issuance endpoint. Mutations require CSRF verification, protected request bodies are bounded before JSON parsing, validation failures do not echo input, and plaintext responses are marked `no-store`.

The reference application must bind this API to loopback unless a later threat review adds authenticated TLS termination. It must never mount the legacy routes into the same trust boundary.

## Workspace execution

The Docker adapter constructs a pinned, no-pull container request with no network, a read-only root filesystem, dropped Linux capabilities, `no-new-privileges`, an unprivileged numeric user, PID, memory, CPU and time limits, a bounded temporary filesystem, no captured process output, and one explicit workspace mount.

Execution remains disabled. Unit tests verify command construction and failure behavior, but a live Docker conformance run could not be performed because the local daemon was unavailable. Enabling execution requires:

1. a digest-pinned, reviewed sandbox image already present on the host;
2. successful escape, network, mount, resource, timeout, and cancellation probes;
3. confirmation that the deployment uses the expected Docker context and daemon isolation;
4. an independent security review; and
5. an explicit capability and one-use owner approval for each execution request.
