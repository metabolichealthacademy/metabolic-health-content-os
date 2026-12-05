# Social Media OS V2.0 — offline foundation

The registry in content_os.social.v2 contains user-provided public destinations for YouTube, two Instagram accounts, Facebook, TikTok, X, Threads, Reddit profile and community, Substack and the website. Pinterest remains optional and unconfigured. URLs are not authenticated account identifiers.

The existing Instagram ReleasePlan remains unchanged. The new module supplies platform-specific draft instructions and preserves the 13 Instagram module names. It does not implement autonomous content generation, research, replies, moderation, DMs or account connections. Use the existing Shared Brain and evidence workflow to produce a complete reviewable brief, then supply human-reviewed platform text to draft_package. All outputs are drafts.

Asset references use SHA-256 of local files, stable identifiers and license notes. Keep media, credentials, personal information and private records outside this public repository. The approved R01 v0.4 template records the production specifications, not a redistribution license or approval for new content.

Use review_preview to check the exact brief and package fingerprints against existing Studio review receipts. These receipts are structural checks only, not authenticated human approvals. Changes require fresh review. No export, deployment, external action, paid API or publishing adapter is enabled; publish always raises PermissionError. Do not treat chat approval or a model-generated receipt as release authorization.

Analytics accepts manually supplied nonnegative aggregate counts only and marks them unverified. No platform fetch, fabricated metrics, private messages or user-level data. Compare platform definitions before aggregating. Persistent asset storage, authenticated approvals, API routing, analytics dashboards, and live platform integration are separate future milestones.

Validation: run ruff check . and pytest. Keep changes in draft PR until CI and human review pass. Never auto-merge or publish.
