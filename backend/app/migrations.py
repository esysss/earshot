"""Numbered schema changes. PRAGMA user_version records the last one applied.

Never edit a released step; add a new one. db.init() copies the database to data/backups before running any.
"""


def v1(c):
    """Baseline: the tables in schema.sql."""


def v2(c):
    c.execute("""CREATE TABLE IF NOT EXISTS narration (       -- what is spoken compared with what is printed
        sentence_id INTEGER PRIMARY KEY REFERENCES sentences(id) ON DELETE CASCADE,
        status TEXT NOT NULL CHECK (status IN ('match','differs','review')),
        transcript TEXT NOT NULL DEFAULT '',             -- first recogniser, or your correction
        second_transcript TEXT,                          -- independent recogniser; only where the first differed
        diffs_json TEXT NOT NULL DEFAULT '[]', reasons_json TEXT NOT NULL DEFAULT '[]',
        queue TEXT CHECK (queue IN ('timing','wording','no_audio')),   -- why it was flagged; kept after approval
        decided_by TEXT NOT NULL DEFAULT 'auto' CHECK (decided_by IN ('auto','user')), decided_at TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_narration_queue ON narration(queue,status)")
    cols = {r[1] for r in c.execute("PRAGMA table_info(sentence_audio)")}
    if "auto_json" not in cols:      # the automatic timing, so that a manual change can be undone
        c.execute("ALTER TABLE sentence_audio ADD COLUMN auto_json TEXT")


STEPS = [v1, v2]
LATEST = len(STEPS)


def apply(c):
    at = c.execute("PRAGMA user_version").fetchone()[0]
    for n in range(at, LATEST):
        with c:
            c.execute("BEGIN")
            STEPS[n](c)
            c.execute(f"PRAGMA user_version={n + 1}")
