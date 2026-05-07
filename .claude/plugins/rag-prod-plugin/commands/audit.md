---
description: Audit recent answers for ungrounded citations; report contract violations.
argument-hint: "[days=7]"
---

Run the citation-audit skill against the last N days of queries. Reports any answer that:

1. Was not the canonical refusal text, AND
2. Has zero valid citations after `extract_and_validate`

For each violation, re-run the question through the orchestrator and classify:

- **reproducible** → file a bug. Probable cause: prompt regression or threshold drift.
- **non-reproducible** → likely transient (rate limit, model variance). Note and skip.

Default lookback is 7 days. Override with `days=N` in `$ARGUMENTS`.

Output: a markdown table appended to `docs/audit-reports/<date>.md`. Do not modify the queries or feedback tables.
