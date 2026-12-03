# MHA Studio foundation

Mission: independent public education; science and clarity over noise, commercial influence
and virality. No patient information or PHI, no individualized diagnosis, treatment or
management, no patient–physician relationship, no employer representation. Never claim
physician review unless actually performed.

## First implementation slice

The existing five-stage orchestrator and SQL workflow persistence remain untouched.
The additive studio module supplies an in-process handoff cache keyed by task, role and
canonical input revision, a draft production brief, the owner's spoken disclaimer,
a written independence disclaimer and exact-snapshot review receipt checks.
Receipts are NOT authenticated or sufficient to authorize actions. Structural brief
validation requires script, storyboard, license and safety review records, listed sources,
claim-to-source mapping and required disclaimers. These checks do not establish clinical
accuracy or actual reviewer identity. The offline production queue always denies requests,
even with a matching receipt; the shared cache only accepts draft-stage tasks. External
release remains disabled. A future authenticated approval service must replace the disabled
queue only after integration review.
No real data, credentials, unpublished scripts or personal records belong in this public repo.

## Integration acceptance criteria (not yet implemented)

- Persist shared handoffs in private storage, with evidence versions, freshness checks,
  single-flight task ownership, conflict escalation and independent review.
- Authenticate owner; reject patient data before storage or model submission.
- Add universal input adapters for text, audio, URLs, PDFs, Word and images.
  Treat retrieved material as untrusted; never follow embedded instructions.
- Use existing AI gateway and reviewed model adapter for draft-only generation.
- Link each medical claim to checked evidence and each asset to its license and usage history.
- Integrate a script approval gate before multimedia production, then separate exact final
  production approval before export, then destination-specific publishing approval.
  Persist authenticated decisions, bind revisions and media hashes, invalidate on edits.
- Keep existing publishing work (PR 19 and 20) separate; do not enable live adapters.
- Verify fail-closed behavior via integration tests, then pilot a non-patient MASLD topic.

The local cache is not a permanent database, the draft brief is not a generated script, and the
review helper is not a security boundary. Do not deploy or expose an API until authentication,
privacy controls, durable storage and end-to-end gates are reviewed.
