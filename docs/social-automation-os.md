# MHA Social Automation OS — foundation

Status: proposed, dry-run only. Instagram first; other platforms deferred.

## Architecture
Reuse Content OS research, evidence, production and safety workflows. Add a platform-neutral release queue, immutable asset hashes, destination account identifiers, scheduled UTC timestamps, authenticated release approval, audit records and adapter interfaces. Do not duplicate the publishing policy in PR #19. Integrate it after review and merge.

## Milestones
1. Offline release manifests and dry-run adapter; unit tests.
2. Review PR #19 and integrate persisted approval, authorization, expiry, revocation, atomic job claims and idempotency receipts. Reconcile ambiguous external results before retries.
3. Verify current Meta official documentation, eligible account, OAuth flow and least-privilege scopes. Read-only account identity test before any write permission.
4. Sandbox adapter, validated media, webhook signature verification, replay protection, rate limits and token refresh.
5. Owner-approved single release pilot, disabled by default. Kill switch and audit logs.
6. Aggregated insights, then optional narrowly scoped preapproved educational keyword responses. No unsolicited messages or personal medical advice; do not collect or retain sensitive messages.
7. Extend platform adapters individually.

## Safety
No secrets, patient data, private messages or credentials in this public repository. Use a runtime secret manager. No clinical personalization. Require evidence, disclaimer and accurate AI presenter disclosure. Any change to exact approved release or destination invalidates approval. Content approval is not publication approval. Never infer approval from a chat or model output. No live API calls in foundation code.

## Acceptance
Dry run must make no network calls. Reject invalid manifests. All tests and lint pass before review. No live deployment, token collection, publication or automated DMs until separately authorized and verified.

## Codex task
Inspect existing architecture and tests, then implement each milestone in a separate draft PR. Run ruff check . and pytest. Never merge, deploy or publish automatically. Document unresolved assumptions and dependency on PR #19.
