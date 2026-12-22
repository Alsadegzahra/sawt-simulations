-- Storage for source conversations and versioned tests (DECISIONS.md D17, D32, D33).
-- Append-only: rows are never updated or deleted (enforced by the triggers below).

CREATE TABLE IF NOT EXISTS source_conversations (
    id              INTEGER PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('saved_run', 'pasted_transcript')),
    run_id          TEXT,               -- set when kind = 'saved_run'
    raw_text        TEXT,               -- the pasted text, when kind = 'pasted_transcript'
    transcript_json TEXT NOT NULL,      -- [{"speaker": "caller"|"agent", "text": ...}, ...]
    evidence_json   TEXT,               -- tool calls etc., only for saved runs
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tests (
    id                      INTEGER PRIMARY KEY,
    slug                    TEXT NOT NULL,
    source_conversation_id  INTEGER NOT NULL REFERENCES source_conversations(id),
    created_at              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS test_versions (
    id           INTEGER PRIMARY KEY,
    test_id      INTEGER NOT NULL REFERENCES tests(id),
    version      INTEGER NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('draft', 'ready')),
    fields_json  TEXT NOT NULL,         -- {field: {value, label, source, quote, quote_status}}
    checks_json  TEXT NOT NULL,         -- readiness: missing confirmations, trigger-line check
    created_at   TEXT NOT NULL,
    created_by   TEXT NOT NULL,         -- e.g. "convert (gpt-4.1)" or "reviewer"
    note         TEXT,
    UNIQUE (test_id, version)
);

CREATE TRIGGER IF NOT EXISTS no_update_sources BEFORE UPDATE ON source_conversations
BEGIN SELECT RAISE(ABORT, 'source_conversations is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_delete_sources BEFORE DELETE ON source_conversations
BEGIN SELECT RAISE(ABORT, 'source_conversations is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_update_tests BEFORE UPDATE ON tests
BEGIN SELECT RAISE(ABORT, 'tests is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_delete_tests BEFORE DELETE ON tests
BEGIN SELECT RAISE(ABORT, 'tests is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_update_versions BEFORE UPDATE ON test_versions
BEGIN SELECT RAISE(ABORT, 'test_versions is append-only: add a new version instead'); END;
CREATE TRIGGER IF NOT EXISTS no_delete_versions BEFORE DELETE ON test_versions
BEGIN SELECT RAISE(ABORT, 'test_versions is append-only'); END;
