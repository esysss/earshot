"""One import job in its own process, so a crash or memory spike never takes the app down.
Usage: python -m app.worker <job id>"""
import sys
import traceback

from .db import connect
from .pipeline import importer


def main(job_id: int) -> int:
    try:
        importer.run(job_id)
    except Exception as e:
        traceback.print_exc()
        c = connect()
        with c:
            c.execute("UPDATE jobs SET error=?,updated_at=datetime('now') WHERE id=?", [f"{type(e).__name__}: {e}"[:500], job_id])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1])))
