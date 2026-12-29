# Database

SQLite in WAL mode, created from [`schema.sql`](../backend/app/schema.sql) at first start. One person uses one file, so a database server would add work without a benefit; every table still carries `user_id` where needed.

| Area | Tables |
|---|---|
| Library | `books`, `documents`, `audio_files`, `audio_markers`, `jobs` |
| Text and sound | `chapters`, `chapter_audio` (virtual audiobook), `sentences`, `sentence_audio` (times, confidence, status, word times, first automatic result), `narration` (wording status, both transcripts, differences, reasons, who decided) |
| Practice | `sessions`, `attempts`, `spelling_errors`, `sentence_progress`, `chapter_progress` (exact position and draft) |
| Learning | `vocabulary` (with SM-2 state), `reviews` |
| Person | `users`, `preferences` |

`attempts` and `spelling_errors` are append-only history. `sentence_progress` is the current state and never goes back from completed.

`PRAGMA user_version` holds the schema version (2). [`migrations.py`](../backend/app/migrations.py) updates older files after saving a copy to `data/backups`. A file from a newer version is refused. See [backup and restore](BACKUP_AND_MOVE.md).
