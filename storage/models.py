"""SQLite table definitions for the Internet Scrubber."""

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS raw_content (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    content_id TEXT NOT NULL UNIQUE,
    title TEXT,
    body TEXT,
    author TEXT,
    url TEXT,
    platform_metadata TEXT,  -- JSON
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS keyword_matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_content_id INTEGER NOT NULL,
    pattern_scores TEXT,  -- JSON: {"pattern": score, ...}
    total_score REAL NOT NULL,
    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (raw_content_id) REFERENCES raw_content(id)
);

CREATE TABLE IF NOT EXISTS opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_content_id INTEGER NOT NULL,
    opportunity_score REAL,
    market_size_estimate TEXT,
    ai_feasibility REAL,
    willingness_to_pay REAL,
    competition_level TEXT,
    suggested_approach TEXT,
    claude_analysis TEXT,  -- JSON
    status TEXT DEFAULT 'new' CHECK(status IN ('new', 'reviewing', 'pursuing', 'rejected')),
    user_notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (raw_content_id) REFERENCES raw_content(id)
);

CREATE TABLE IF NOT EXISTS job_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_name TEXT NOT NULL,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMP,
    items_fetched INTEGER DEFAULT 0,
    items_passed_tier1 INTEGER DEFAULT 0,
    items_passed_tier2 INTEGER DEFAULT 0,
    errors TEXT,
    status TEXT DEFAULT 'running' CHECK(status IN ('running', 'completed', 'failed'))
);

CREATE INDEX IF NOT EXISTS idx_raw_content_source ON raw_content(source);
CREATE INDEX IF NOT EXISTS idx_raw_content_fetched ON raw_content(fetched_at);
CREATE INDEX IF NOT EXISTS idx_keyword_matches_score ON keyword_matches(total_score);
CREATE INDEX IF NOT EXISTS idx_opportunities_score ON opportunities(opportunity_score);
CREATE INDEX IF NOT EXISTS idx_opportunities_status ON opportunities(status);
CREATE INDEX IF NOT EXISTS idx_job_runs_name ON job_runs(job_name);
"""
