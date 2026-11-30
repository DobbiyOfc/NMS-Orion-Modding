-- OrionReflect Adaptive Engine v5.0 — Persistent Historical Knowledge Schema

CREATE TABLE IF NOT EXISTS builds (
    build_id      TEXT PRIMARY KEY,
    pe_timestamp  TEXT NOT NULL,
    image_size    INTEGER NOT NULL,
    text_hash     TEXT NOT NULL,
    exe_size      INTEGER NOT NULL,
    analyzed_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS symbols (
    symbol_name   TEXT PRIMARY KEY,
    category      TEXT NOT NULL DEFAULT 'function',
    is_hook       INTEGER NOT NULL DEFAULT 0,
    description   TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS signatures (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_name   TEXT NOT NULL,
    build_id      TEXT NOT NULL,
    rva           INTEGER NOT NULL,
    pattern       TEXT NOT NULL,
    hit_count     INTEGER NOT NULL DEFAULT 1,
    confidence    REAL NOT NULL DEFAULT 100.0,
    source        TEXT NOT NULL DEFAULT 'aob',
    UNIQUE(symbol_name, build_id)
);

CREATE TABLE IF NOT EXISTS semantic_fingerprints (
    symbol_name   TEXT NOT NULL,
    build_id      TEXT NOT NULL,
    fingerprint_json TEXT NOT NULL,
    PRIMARY KEY (symbol_name, build_id)
);

CREATE TABLE IF NOT EXISTS struct_fields (
    struct_name   TEXT NOT NULL,
    field_name    TEXT NOT NULL,
    build_id      TEXT NOT NULL,
    offset        INTEGER NOT NULL,
    confidence    REAL NOT NULL DEFAULT 100.0,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (struct_name, field_name, build_id)
);

CREATE TABLE IF NOT EXISTS evidences (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    build_id      TEXT NOT NULL,
    target_type   TEXT NOT NULL,
    target_name   TEXT NOT NULL,
    evidence_type TEXT NOT NULL,
    weight        REAL NOT NULL,
    details       TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS validation_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    build_id      TEXT NOT NULL,
    run_at        TEXT NOT NULL,
    compatibility_pct REAL NOT NULL,
    summary_json  TEXT NOT NULL
);
