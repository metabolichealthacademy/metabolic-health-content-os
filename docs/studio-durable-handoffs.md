# Durable handoffs: offline implementation slice

This stacked change depends on PR #22. It adds a local SQLite implementation of
immutable draft-stage handoffs. A fresh instance can recover completed work.
Exact canonical input hashes separate revisions; conflicting writes are rejected.
The unique database key prevents duplicate records, not duplicate concurrent AI calls.

Only synthetic or already screened educational metadata may be used. No actual patient
information, credentials or unpublished materials should be committed. This module is not
a privacy filter, authenticated service, encrypted store or deployment configuration.
Store the database outside the repository in a private location.

Production, export and publish handoffs are rejected by this store. It does not
persist or grant approvals. Existing release locks remain unchanged.

Next: integrate the store with the existing orchestrator after independent review of
PR #22, define evidence freshness and single-flight ownership, and implement authenticated
approval persistence before enabling real production. No live model calls or media exports.
