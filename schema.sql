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

-- Runs and results (D35, D53). A run row is written once the run has finished and its record
-- is saved; a result row once it is evaluated. A run can get more results later (a newer
-- evaluator), never a changed one.
CREATE TABLE IF NOT EXISTS runs (
    id              INTEGER PRIMARY KEY,
    run_id          TEXT NOT NULL UNIQUE,  -- the runs/<run_id>/ folder (the evidence)
    test_id         INTEGER NOT NULL REFERENCES tests(id),
    test_version    INTEGER NOT NULL,
    agent_version   TEXT NOT NULL,
    trigger_mode    TEXT NOT NULL CHECK (trigger_mode IN ('exact', 'variant')),
    variant_id      TEXT,
    settings_json   TEXT NOT NULL,         -- the run's meta.json: models, voices, turn-taking...
    end_reason      TEXT,
    created_at      TEXT NOT NULL,
    FOREIGN KEY (test_id, test_version) REFERENCES test_versions(test_id, version)
);

CREATE TABLE IF NOT EXISTS results (
    id                 INTEGER PRIMARY KEY,
    run_id             TEXT NOT NULL REFERENCES runs(run_id),
    evaluator_version  TEXT NOT NULL,      -- e.g. "policy_check v2"
    outcome            TEXT NOT NULL CHECK (outcome IN
                         ('pass', 'behavioural failure', 'execution failure', 'inconclusive')),
    why                TEXT NOT NULL,
    flags_json         TEXT NOT NULL,
    evidence_json      TEXT NOT NULL,      -- which turn, which tool call
    created_at         TEXT NOT NULL,
    UNIQUE (run_id, evaluator_version)
);

CREATE TRIGGER IF NOT EXISTS no_update_runs BEFORE UPDATE ON runs
BEGIN SELECT RAISE(ABORT, 'runs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_delete_runs BEFORE DELETE ON runs
BEGIN SELECT RAISE(ABORT, 'runs is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_update_results BEFORE UPDATE ON results
BEGIN SELECT RAISE(ABORT, 'results is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_delete_results BEFORE DELETE ON results
BEGIN SELECT RAISE(ABORT, 'results is append-only'); END;

-- Reviewer verdicts on results (D85). Append-only: a new review never changes the
-- evaluator's result or an earlier review; the newest review of a result is the current one.
CREATE TABLE IF NOT EXISTS reviews (
    id                 INTEGER PRIMARY KEY,
    run_id             TEXT NOT NULL,       -- the runs/<run_id>/ folder
    evaluator_version  TEXT NOT NULL,       -- the result reviewed (e.g. "evaluator v9")
    evaluator_outcome  TEXT NOT NULL,       -- what the evaluator said, kept beside the verdict
    verdict            TEXT NOT NULL CHECK (verdict IN ('agree', 'override')),
    outcome            TEXT NOT NULL CHECK (outcome IN
                         ('pass', 'behavioural failure', 'execution failure', 'inconclusive')),
    reason             TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    reviewer           TEXT NOT NULL CHECK (length(trim(reviewer)) > 0),
    created_at         TEXT NOT NULL,
    CHECK ((verdict = 'agree' AND outcome = evaluator_outcome)
        OR (verdict = 'override' AND outcome <> evaluator_outcome))
);

CREATE TRIGGER IF NOT EXISTS no_update_reviews BEFORE UPDATE ON reviews
BEGIN SELECT RAISE(ABORT, 'reviews is append-only: add a new review instead'); END;
CREATE TRIGGER IF NOT EXISTS no_delete_reviews BEFORE DELETE ON reviews
BEGIN SELECT RAISE(ABORT, 'reviews is append-only'); END;
