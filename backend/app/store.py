"""Transactional local persistence. All original observations are immutable after processing."""
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


def root() -> Path:
    path = Path(os.getenv('RISKVAULT_DATA_DIR', str(Path(__file__).resolve().parents[1] / 'storage'))).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def connection():
    db = sqlite3.connect(root() / 'riskvault.sqlite3', timeout=30)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS submissions (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        db.commit()
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def all_submissions():
    with connection() as db:
        return [decode(row[0]) for row in db.execute('SELECT payload FROM submissions ORDER BY rowid DESC')]


def decode(payload):
    submission = json.loads(payload)
    # Populate explicit parent links for local snapshots created before this model.
    for item in submission['documents'] + submission['properties'] + submission['claims']:
        item.setdefault('submission_id', submission['id'])
    return submission


def get(submission_id):
    with connection() as db:
        row = db.execute('SELECT payload FROM submissions WHERE id=?', (submission_id,)).fetchone()
        return decode(row[0]) if row else None


def insert(submission):
    with connection() as db:
        db.execute('INSERT INTO submissions VALUES (?,?)', (submission['id'], json.dumps(submission)))


def mutate(submission_id, update):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT payload FROM submissions WHERE id=?', (submission_id,)).fetchone()
        if not row: raise KeyError(submission_id)
        submission = decode(row[0])
        result = update(submission)
        db.execute('UPDATE submissions SET payload=? WHERE id=?', (json.dumps(submission), submission_id))
        return result
