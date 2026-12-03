PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS jobs (
  id                TEXT PRIMARY KEY,
  url               TEXT NOT NULL,
  kind              TEXT NOT NULL,
  quality           TEXT NOT NULL,
  custom_format     TEXT,
  playlist_items    TEXT,
  options_json      TEXT NOT NULL DEFAULT '{}',
  status            TEXT NOT NULL,
  progress          REAL NOT NULL DEFAULT 0,
  speed             INTEGER,
  eta               INTEGER,
  downloaded_bytes  INTEGER,
  total_bytes       INTEGER,
  current_title     TEXT,
  current_index     INTEGER,
  total_items       INTEGER,
  output_dir        TEXT,
  error_code        TEXT,
  error_message     TEXT,
  cancel_requested  INTEGER NOT NULL DEFAULT 0,
  created_at        TEXT NOT NULL,
  started_at        TEXT,
  finished_at       TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at);

CREATE TABLE IF NOT EXISTS files (
  id             TEXT PRIMARY KEY,
  job_id         TEXT REFERENCES jobs(id) ON DELETE SET NULL,
  relative_path  TEXT NOT NULL UNIQUE,
  title          TEXT NOT NULL,
  size           INTEGER NOT NULL,
  mime           TEXT NOT NULL,
  created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_files_created ON files(created_at DESC);

CREATE TABLE IF NOT EXISTS settings (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
