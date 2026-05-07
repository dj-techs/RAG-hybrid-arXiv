# `.claude/` — Claude Code wiring for rag-prod

This directory configures Claude Code (the CLI / IDE agent) to operate this repo safely and effectively. Everything here is checked into git; per-developer settings go in `.claude/settings.local.json` (gitignored).

## Layout

```
.claude/
├── settings.json              # repo-shared permissions, hooks, env
├── mcp.json                   # MCP servers wired to this repo
├── agents/                    # subagent definitions (read-only by default)
│   ├── rag-evaluator.md       # detects retrieval regressions
│   ├── prompt-tuner.md        # safe prompt edits with auto-revert
│   └── corpus-curator.md      # extends corpus + eval set
├── skills/                    # task-specific operating manuals
│   ├── eval-debug/SKILL.md
│   ├── retrieval-debug/SKILL.md
│   ├── citation-audit/SKILL.md
│   ├── schema-migration/SKILL.md
│   ├── ingest-batch/SKILL.md
│   └── tuning-experiment/SKILL.md
└── plugins/
    └── rag-prod-plugin/        # distributable bundle (manifest + commands)
        ├── plugin.json
        ├── commands/{eval,ingest,audit}.md
        └── README.md
```

## Trust model

`settings.json` enforces three levels:

- **allow** — read-only ops, `make`, `uv`, `docker compose`, `git status/diff/log`, localhost curls
- **ask** — `git push`, `fly deploy`, `make migrate*` (destructive or shared-state)
- **deny** — `rm -rf`, force-push, hard-reset, `fly destroy`, `fly secrets unset`, reads of `.env`/`secrets/`/`*.pem`

A `PostToolUse` hook formats edited Python files with ruff so commits are always formatted.

## How agents and skills compose

A user request like "did this prompt change regress retrieval?" triggers:

1. `prompt-tuner` makes the edit + bumps `PROMPT_VERSION`
2. It hands off to `rag-evaluator` for the smoke eval
3. `rag-evaluator` produces a regression report and returns ship/tune/revert

Slash commands (`/eval`, `/ingest`, `/audit`) are the operator-facing one-liners; they invoke the corresponding skill internally.

## Why an MCP server?

`rag-prod-internal` (under `packages/ragcore/src/ragcore/mcp_server.py`) exposes corpus + eval state to Claude Code without making it run shell commands. Tools:

- `list_eval_runs` / `get_eval_run`
- `corpus_stats`
- `ingest_status`
- `debug_retrieve`

This means the `rag-evaluator` agent can read eval history without DB credentials in its tool allowlist.
