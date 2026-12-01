# Offline approval center

Stacked on PR #24. Local single-owner setup and fresh password authentication per decision.
Passwords use salted PBKDF2-HMAC-SHA256; no password or raw approval snapshot is persisted.
The ledger records decision, project, gate, revision, hash, owner and UTC timestamp.
The latest decision for each project/gate supersedes earlier decisions. Tests use synthetic
data only. No API, remote login or production adapter is enabled.

## Review boundaries

This is a local prototype, not a production authorization boundary. The trusted operator
must initialize the owner in a protected environment. A person with direct database or
process access can bypass the ledger. Private filesystem permissions, authentication
integration, rate limiting, secure credential recovery, tamper-resistant audit storage,
privacy screening and server-side authorization are outstanding. No real credentials
or private production data belong in this public repository.

The caller supplies project, revision and snapshot: a future authenticated service must
derive these from authoritative persisted workflow state, require complete validated
artifacts and enforce ordered gates and downstream invalidation atomically. This ledger
does not enforce gate prerequisites or authorize execution. Existing offline production
and external release locks remain unchanged. No physician review is claimed by the code.

Before live OpenAI integration: independently review PRs 22–25, run CI, implement
trusted identity and workflow integration, verify privacy and approval enforcement.
