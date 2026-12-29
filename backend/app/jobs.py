"""A small durable queue: jobs live in the database, run one at a time, retry, and survive restarts."""
import subprocess
import sys
import threading
from pathlib import Path

from . import config
from .db import connect, tx

_wake = threading.Event()


def enqueue(book_id: int) -> int:
    with tx() as c:
        r = c.execute("SELECT id FROM jobs WHERE book_id=? AND status IN ('queued','running')", [book_id]).fetchone()
        if r:
            return r["id"]
        jid = c.execute("INSERT INTO jobs(book_id,kind,stage) VALUES (?,'import','queued')", [book_id]).lastrowid
        c.execute("UPDATE books SET status='processing' WHERE id=?", [book_id])
    _wake.set()
    return jid


def _loop():
    c = connect()
    with c:
        c.execute("UPDATE jobs SET status='queued' WHERE status='running'")
    while True:
        j = c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if not j:
            _wake.wait(5)
            _wake.clear()
            continue
        with c:
            c.execute("UPDATE jobs SET status='running',attempts=attempts+1,error=NULL WHERE id=?", [j["id"]])
        p = subprocess.run([sys.executable, "-m", "app.worker", str(j["id"])], cwd=Path(__file__).parents[1])
        with c:
            if p.returncode == 0:
                c.execute("UPDATE jobs SET status='done' WHERE id=?", [j["id"]])
            elif j["attempts"] + 1 <= config.MAX_AUTO_RETRIES:
                c.execute("UPDATE jobs SET status='queued',message='Retrying' WHERE id=?", [j["id"]])
            else:
                c.execute("UPDATE jobs SET status='failed',error=COALESCE(error,'The process stopped unexpectedly') WHERE id=?", [j["id"]])
                c.execute("UPDATE books SET status='failed' WHERE id=?", [j["book_id"]])


def start():
    threading.Thread(target=_loop, daemon=True).start()
