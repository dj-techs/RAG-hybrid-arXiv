---
name: schema-migration
description: Generate, review, and apply alembic migrations safely. Use when the user adds/removes a column or table in ragcore.db.models, or asks to "migrate the DB". Enforces additive-on-main + two-step destructive changes.
allowed-tools: Bash, Read, Edit, Glob
---

# schema-migration

Generate and apply Postgres migrations without breaking prod.

## Workflow

1. **Confirm the model change** is on disk (`packages/ragcore/src/ragcore/db/models.py`). Show the user the diff before generating a migration.

2. **Generate the migration:**
   ```bash
   make revision MSG="<short, imperative — e.g. 'add cost_usd to queries'>"
   ```
   This runs `alembic revision --autogenerate`.

3. **Open the generated file** under `packages/ragcore/src/ragcore/db/migrations/versions/`. Hand-review it. Common autogen mistakes:
   - drops a column that you only renamed → fix to use `op.alter_column(... new_column_name=...)`
   - drops an index that has a name autogen didn't recognize → preserve it
   - uses `op.execute('CREATE INDEX ...')` for HNSW — verify the params match the model
   - misses `Computed(...)` columns (`content_tsv`) — don't silently regenerate them

4. **Run dry-run SQL** to inspect what alembic will execute:
   ```bash
   uv run alembic -c packages/ragcore/alembic.ini upgrade head --sql > /tmp/migration.sql
   ```
   Read the SQL. Look for `DROP` of anything load-bearing.

5. **Apply** with the user's explicit consent — migrations are flagged `ask` in settings.json, but you should also state the impact:
   ```bash
   make migrate
   ```

## Two-step destructive rule

If the migration drops/renames a column already in prod:

- **Step 1 (this PR):** add the new column, dual-write code, deploy.
- **Step 2 (next PR, after a release cycle):** drop the old column.

Never combine these in one PR — rollback safety depends on the gap.

## Hard rules

- Never run `migrate-down` against prod without explicit confirmation.
- Never edit a migration that's already been applied to prod (its hash is in `alembic_version`). Write a new migration instead.
- Never modify migrations under `versions/` that are not yours (someone else's PR).
