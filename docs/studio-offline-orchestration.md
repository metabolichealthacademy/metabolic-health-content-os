# Offline Studio orchestration

Stacked on PR #23. The opt-in OfflineStudio adapter reuses the existing deterministic
research, evidence and content agents and state machine. It persists exact-input
results and runs the independent safety agent on every safety pass.

The cache key includes a manually versioned agent contract, source and claim snapshots,
audience, topic, revision counter and upstream draft artifacts. Bump CACHE_REVISION
when the agent or schema changes. This is not a live evidence freshness check or a
single-flight lock for concurrent execution. Invalid cached output fails validation.

The offline adapter deliberately stops before production even when safety passes.
It does not alter the existing API or authorize production. Use synthetic or previously
screened educational inputs only; no actual patient data. No live model calls,
authentication, media rendering, export or publication are introduced.

Integration acceptance: run Ruff and pytest, independently review the stacked PRs,
then add authenticated durable approvals and privacy screening before any live provider
or production adapter. Do not treat structural citations or automated safety as physician
review. No actual production is approved by these tests.
