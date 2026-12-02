"""PC-local storage for completed serial transcripts."""

from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3


def history_path():
    state = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME")
    directory = Path(state) if state else Path.home() / ".local" / "state"
    return directory / "ASRAccelerator" / "serial-transcripts.sqlite3"


class TranscriptHistory:
    def __init__(self, path):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=0.1)
        try:
            with self.db:
                self.db.execute("""CREATE TABLE IF NOT EXISTS transcript (
                    id INTEGER PRIMARY KEY, instance TEXT NOT NULL, session TEXT NOT NULL,
                    completed_at TEXT NOT NULL, text TEXT NOT NULL, UNIQUE(instance, session))""")
        except sqlite3.Error:
            self.db.close()
            raise

    def entries(self):
        with closing(self.db.execute("""SELECT id, instance, session, completed_at
                                        FROM transcript ORDER BY id DESC""")) as rows:
            return rows.fetchall()

    def add(self, transcript):
        instance, session = transcript.identity
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.db:
            self.db.execute("""INSERT INTO transcript(instance, session, completed_at, text)
                               VALUES (?, ?, ?, ?) ON CONFLICT(instance, session) DO NOTHING""",
                            (instance, session, timestamp, transcript.text))
            return self.db.execute("SELECT id FROM transcript WHERE instance=? AND session=?",
                                   (instance, session)).fetchone()[0]

    def get(self, key):
        return self.db.execute("SELECT text FROM transcript WHERE id=?", (key,)).fetchone()[0]

    def close(self):
        self.db.close()
