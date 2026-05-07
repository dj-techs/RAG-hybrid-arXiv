# rag-prod plugin

Bundles the AI-side operating manual for the rag-prod RAG system into one installable plugin.

## What's in here

| component | type | purpose |
|---|---|---|
| `rag-evaluator` | subagent | Detect retrieval-quality regressions before merge |
| `prompt-tuner` | subagent | Safely modify pinned prompts; auto-revert if citation correctness drops |
| `corpus-curator` | subagent | Extend the indexed corpus + the golden eval set |
| `eval-debug` | skill | Open a failing eval run and explain the bottom-N failures |
| `retrieval-debug` | skill | Side-by-side BM25/dense/RRF/rerank for a query |
| `citation-audit` | skill | Periodically check the queries table for contract violations |
| `schema-migration` | skill | Generate + review alembic migrations safely |
| `ingest-batch` | skill | Sane wrapper around `rag ingest arxiv` |
| `tuning-experiment` | skill | Run + document a tuning experiment end-to-end |
| `/eval` | slash command | One-line invocation of the smoke eval |
| `/ingest` | slash command | One-line invocation of an arXiv batch |
| `/audit` | slash command | One-line invocation of the citation audit |
| `rag-prod-internal` | MCP server | Programmatic access to corpus stats, eval runs, debug retrieve |

## Install

This plugin is consumed in-place via `.claude/` in the rag-prod repo. To package and share:

```bash
zip -r rag-prod-plugin.zip .claude/plugins/rag-prod-plugin .claude/skills .claude/agents
```

Or publish via the Claude Code plugin registry once it accepts community plugins.

## Customizing per-org

Most orgs that want to use rag-prod will fork the repo. They should:

1. Edit `CLAUDE.md` to swap "arXiv ML/AI papers" for their corpus.
2. Edit `data/eval/golden_v1.jsonl` (or replace with a domain-specific eval set).
3. Tune thresholds in `_default_thresholds()` to their corpus's natural difficulty.

## Versioning

Plugin version follows `plugin.json`. Bump when:

- a subagent or skill changes its behavior contract
- a new tool is added to the MCP server
- the wire shape of a slash command changes
