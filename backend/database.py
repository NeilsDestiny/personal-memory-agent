"""SQLite queue and application storage shared with the single host worker."""
import json
import os
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("PMA_DATA", ROOT / "data"))
AUDIO = DATA / "recordings"


@contextmanager
def db():
    with closing(sqlite3.connect(DATA / "memory.db", timeout=15)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        with c:
            yield c


def init():
    AUDIO.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS records(
          id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
          created TEXT DEFAULT (datetime('now','+8 hours')), filename TEXT,
          status TEXT DEFAULT 'queued', progress INTEGER DEFAULT 0, error TEXT,
          transcript TEXT DEFAULT '[]', summary TEXT DEFAULT '[]', raw TEXT DEFAULT '[]',
          body TEXT DEFAULT '', attempts INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS todos(
          id INTEGER PRIMARY KEY, record TEXT REFERENCES records(id), source TEXT,
          text TEXT NOT NULL, owner TEXT, due TEXT, state TEXT DEFAULT 'candidate');
        CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, expires INTEGER);
        """)


def enqueue(title,kind,filename=None,rows=None,key=None):
    key=key or uuid4().hex
    with db() as c:
        c.execute("INSERT INTO records(id,title,kind,filename,transcript,body) VALUES(?,?,?,?,?,?)",
                  (key,title,kind,filename,json.dumps(rows or [],ensure_ascii=False),
                   "\n".join(r['text'] for r in rows or [])))
    return {"id":key,"status":"queued"}


def claim():
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT * FROM records WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
        if row:
            c.execute("UPDATE records SET status='running',progress=5,attempts=attempts+1 WHERE id=?",(row['id'],))
            return dict(row)
