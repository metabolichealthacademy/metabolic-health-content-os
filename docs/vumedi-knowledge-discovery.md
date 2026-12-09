# VuMedi clinical knowledge discovery (phase 1)

Status: proposed; no live integration enabled.

Extend the existing ResearchAgent, not the orchestrator or a new autonomous agent. Align with Task 5C reviewed source-manifest loading. VuMedi is a discovery source, never sufficient evidence for a clinical claim.

## Intake and routing

Accept manually supplied topic labels and authorized public reference metadata only. Do not scrape, download, reproduce gated videos/transcripts, store credentials, or ingest PHI. The repository is public; keep private material outside GitHub. No external model calls, subscriptions, or publishing.

Each discovery record has a stable topic ID, canonical topic, aliases, source platform, optional authorized reference URL, discovery date, verification status (unverified by default), and downstream evidence references. Normalize case and whitespace; map known aliases to canonical IDs. Preserve provenance when merging duplicates. Unverified discovery records must never become claim-supporting sources.

ResearchAgent -> discovery normalization -> reviewed primary-source retrieval -> existing EvidenceAgent -> ContentAgent -> SafetyAgent -> ProductionAgent -> human approval. EvidencePath is a proposed verification interface, not an active dependency. Keep discovery metadata separate from verified evidence. No changes to approval or publishing rules.

## Initial taxonomy

- Obesity pharmacotherapy: weight-loss medications, obesity pharmacotherapy
- Incretin physiology and therapeutics: GLP-1 receptor agonists, dual GIP/GLP-1 agonists, semaglutide, tirzepatide, liraglutide
- Emerging obesity therapeutics
- Cardiometabolic comorbidities: obesity and hypertension, obesity and type 2 diabetes (diabesity), cardiovascular outcomes
- Liver disease: obesity and MASLD, obesity and MASH
- Metabolic surgery: comparative outcomes, combination approaches, post-surgical weight regain
- Metabolic risk stratification
- Research questions: treatment nonresponse, liver fibrosis evidence, diabetes outcomes

## Acceptance criteria for implementation

1. Manual discovery ingestion is optional and disabled by default; existing workflows remain unchanged.
2. Duplicate aliases map to one topic; provenance is retained.
3. Missing or invalid metadata fails validation; no credentials or patient information permitted.
4. Discovery-only records cannot satisfy evidence requirements or bypass review.
5. Only independently verified primary research, current guidelines and regulatory sources support claims, with version/date provenance.
6. No network retrieval from VuMedi until authorized access and licensing are confirmed.
7. Tests cover deduplication, provenance, evidence exclusion and preservation of approval gates; Ruff and full pytest coverage pass before merge.
8. EvidencePath integration requires separately reviewed interface and tests; no cross-repository writes in phase 1.

Public education outputs must be original, non-personalized and reviewed before release.
