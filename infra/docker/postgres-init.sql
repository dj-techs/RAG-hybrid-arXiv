-- Bootstrap extensions on first DB creation. Alembic will also CREATE EXTENSION
-- IF NOT EXISTS, but doing it here means an empty volume is immediately ready.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
