"""SQLite handles must be released even while callers retain a reference."""
import sqlite3

import pytest

from simple_voice_interview.db import connect_db


def test_commit_rollback_and_immediate_close(tmp_path):
    path = tmp_path / "lifecycle.db"
    with connect_db(path) as writer:
        writer.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY)")
        writer.execute("INSERT INTO entries VALUES (1)")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        writer.execute("SELECT 1")

    with pytest.raises(sqlite3.IntegrityError):
        with connect_db(path) as failed:
            failed.execute("INSERT INTO entries VALUES (2)")
            failed.execute("INSERT INTO entries VALUES (1)")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        failed.execute("SELECT 1")

    with connect_db(path) as reader:
        assert [row["id"] for row in reader.execute("SELECT id FROM entries")] == [1]
    path.unlink()  # Windows refuses this if the reader still holds the file.
