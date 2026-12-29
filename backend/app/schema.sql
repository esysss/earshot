-- Earshot schema (SQLite, WAL). Times are UTC ISO-8601; local_date is the learner's calendar day.
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS preferences (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, json TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS books (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL, author TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'draft',          -- draft | processing | review | ready | failed
  coverage_json TEXT, verified_at TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  filename TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER, pages INTEGER,
  report_json TEXT);
CREATE TABLE IF NOT EXISTS audio_files (
  id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  filename TEXT NOT NULL, path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER,
  seq INTEGER NOT NULL,                          -- playback position, user-correctable
  name_seq INTEGER, tag_seq INTEGER, tag_total INTEGER, content_pos REAL,
  codec TEXT, sample_rate INTEGER, channels INTEGER, bitrate INTEGER, duration REAL, tags_json TEXT,
  status TEXT NOT NULL DEFAULT 'uploaded',       -- uploaded | probed | transcribed | failed
  error TEXT, words INTEGER, matched_words INTEGER);
CREATE INDEX IF NOT EXISTS ix_audio_book ON audio_files(book_id, seq);
CREATE TABLE IF NOT EXISTS audio_markers (
  id INTEGER PRIMARY KEY, audio_file_id INTEGER NOT NULL REFERENCES audio_files(id) ON DELETE CASCADE,
  title TEXT, start REAL NOT NULL, "end" REAL NOT NULL);

CREATE TABLE IF NOT EXISTS chapters (
  id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, title TEXT NOT NULL, page_start INTEGER, page_end INTEGER,
  included INTEGER NOT NULL DEFAULT 1,           -- 0: front/back matter or not narrated
  match_rate REAL);
CREATE INDEX IF NOT EXISTS ix_chapter_book ON chapters(book_id, position);
-- The virtual audiobook: ordered spans of untouched source files that make up each chapter
CREATE TABLE IF NOT EXISTS chapter_audio (
  id INTEGER PRIMARY KEY, chapter_id INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, audio_file_id INTEGER NOT NULL REFERENCES audio_files(id) ON DELETE CASCADE,
  start REAL NOT NULL, "end" REAL NOT NULL, manual INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_chapter_audio ON chapter_audio(chapter_id, position);

CREATE TABLE IF NOT EXISTS sentences (
  id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  chapter_id INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, kind TEXT NOT NULL DEFAULT 'body',   -- body | heading
  paragraph INTEGER, page INTEGER, text TEXT NOT NULL, original_text TEXT NOT NULL,
  small_caps INTEGER NOT NULL DEFAULT 0, word_count INTEGER NOT NULL, edited INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_sentence_chapter ON sentences(chapter_id, position);
CREATE INDEX IF NOT EXISTS ix_sentence_book ON sentences(book_id, position);
CREATE TABLE IF NOT EXISTS sentence_audio (
  sentence_id INTEGER PRIMARY KEY REFERENCES sentences(id) ON DELETE CASCADE,
  audio_file_id INTEGER REFERENCES audio_files(id) ON DELETE CASCADE, start REAL,
  end_file_id INTEGER REFERENCES audio_files(id) ON DELETE CASCADE, "end" REAL,  -- differs when a sentence crosses files
  confidence REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL,                          -- aligned | review | unmatched | verified
  words_json TEXT);
CREATE INDEX IF NOT EXISTS ix_sentence_audio_status ON sentence_audio(status);

CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',      -- queued | running | done | failed
  stage TEXT, progress REAL NOT NULL DEFAULT 0, message TEXT, attempts INTEGER NOT NULL DEFAULT 0,
  error TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_job_status ON jobs(status, id);

CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE, chapter_id INTEGER, mode TEXT NOT NULL,
  started_at TEXT NOT NULL DEFAULT (datetime('now')), last_at TEXT);
CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  session_id INTEGER REFERENCES sessions(id) ON DELETE SET NULL,
  sentence_id INTEGER NOT NULL REFERENCES sentences(id) ON DELETE CASCADE,
  attempt_no INTEGER NOT NULL, typed TEXT NOT NULL, correct INTEGER NOT NULL, accuracy REAL NOT NULL,
  mode TEXT NOT NULL, duration_ms INTEGER NOT NULL DEFAULT 0, replays INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')), local_date TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_attempt_sentence ON attempts(user_id, sentence_id);
CREATE INDEX IF NOT EXISTS ix_attempt_date ON attempts(user_id, local_date);
CREATE TABLE IF NOT EXISTS spelling_errors (
  id INTEGER PRIMARY KEY, attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL, sentence_id INTEGER NOT NULL REFERENCES sentences(id) ON DELETE CASCADE,
  type TEXT NOT NULL, typed TEXT, expected TEXT, word_key TEXT, corrected_at TEXT);
CREATE INDEX IF NOT EXISTS ix_error_word ON spelling_errors(user_id, word_key);
CREATE TABLE IF NOT EXISTS sentence_progress (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  sentence_id INTEGER NOT NULL REFERENCES sentences(id) ON DELETE CASCADE,
  status TEXT NOT NULL,                          -- completed | skipped | missed | attempted
  attempts INTEGER NOT NULL DEFAULT 0, first_accuracy REAL, best_accuracy REAL, ever_wrong INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT, PRIMARY KEY (user_id, sentence_id));
CREATE TABLE IF NOT EXISTS chapter_progress (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  chapter_id INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  sentence_id INTEGER REFERENCES sentences(id) ON DELETE SET NULL, draft TEXT NOT NULL DEFAULT '', updated_at TEXT,
  PRIMARY KEY (user_id, chapter_id));

CREATE TABLE IF NOT EXISTS vocabulary (             -- one row per difficult word and book, with its SM-2 state
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE, word_key TEXT NOT NULL, word TEXT NOT NULL,
  sentence_id INTEGER REFERENCES sentences(id) ON DELETE SET NULL,
  mistakes INTEGER NOT NULL DEFAULT 0, successes INTEGER NOT NULL DEFAULT 0,
  ease REAL NOT NULL DEFAULT 2.5, interval_days REAL NOT NULL DEFAULT 0, repetitions INTEGER NOT NULL DEFAULT 0,
  due_date TEXT NOT NULL, last_reviewed TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (user_id, book_id, word_key));
CREATE INDEX IF NOT EXISTS ix_vocab_due ON vocabulary(user_id, book_id, due_date);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY, vocabulary_id INTEGER NOT NULL REFERENCES vocabulary(id) ON DELETE CASCADE,
  typed TEXT NOT NULL, correct INTEGER NOT NULL, quality INTEGER NOT NULL, duration_ms INTEGER NOT NULL DEFAULT 0,
  local_date TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')));
