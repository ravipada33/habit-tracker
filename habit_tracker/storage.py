"""Persist habits and completion history in a local SQLite database."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date, datetime, time
from pathlib import Path

from .models import Completion, Habit, Periodicity


_CREATE_HABITS = """
CREATE TABLE habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    periodicity TEXT NOT NULL CHECK (periodicity IN ('daily', 'weekly')),
    created_at TEXT NOT NULL
)
"""

_CREATE_COMPLETIONS = """
CREATE TABLE completions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    habit_id INTEGER NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    completion_date TEXT NOT NULL,
    logged_at TEXT NOT NULL,
    period_start TEXT NOT NULL,
    UNIQUE (habit_id, period_start)
)
"""

# Each final tuple holds the selected calendar days in November 2026.
_DEMO_HABITS = (
    ("Exercise", "Do some physical activity.", Periodicity.DAILY, (*range(2, 18), *range(20, 25))),
    ("Drink 3+ Liters of Water", "Drink at least 3 liters of water.", Periodicity.DAILY, (*range(2, 8), *range(16, 20))),
    ("Reading", "Spend time reading.", Periodicity.DAILY, tuple(range(2, 24))),
    ("Journaling", "Write a short journal entry.", Periodicity.DAILY, tuple(range(9, 13))),
    ("Laundry", "Do a load of laundry.", Periodicity.WEEKLY, (8, 15, 22, 29)),
)


class DuplicateCompletionError(Exception):
    """The habit already has a completion for the selected period."""


class SQLiteStorage:
    """Provide storage operations for a file-backed SQLite database."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open a connection, enforce foreign keys, and manage its transaction."""
        with closing(sqlite3.connect(self.path)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                yield connection

    def initialize(self, *, seed_demo: bool = True) -> None:
        """Create the schema and optionally load the demo on first initialization."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            # Serialize first-time setup so simultaneous callers seed only once.
            connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 1:
                return
            if version != 0:
                raise RuntimeError(f"Unsupported habit database version: {version}")

            connection.execute(_CREATE_HABITS)
            connection.execute(_CREATE_COMPLETIONS)
            if seed_demo:
                _seed_demo_data(connection)
            connection.execute("PRAGMA user_version = 1")

    def create_habit(
        self,
        name: str,
        description: str | None,
        periodicity: Periodicity,
        created_at: datetime,
    ) -> Habit:
        """Save a habit and return it with its assigned ID."""
        with self._connect() as connection:
            return _insert_habit(connection, name, description, periodicity, created_at)

    def get_habit(self, habit_id: int) -> Habit | None:
        """Find a habit by ID."""
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM habits WHERE id = ?", (habit_id,)).fetchone()
        if row is None:
            return None
        return _habit_from_row(row)

    def list_habits(self) -> list[Habit]:
        """Return all saved habits in creation order."""
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM habits ORDER BY id").fetchall()
        return [_habit_from_row(row) for row in rows]

    def update_habit(self, habit_id: int, name: str, description: str | None) -> bool:
        """Edit a habit's name and description and report whether it existed."""
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE habits SET name = ?, description = ? WHERE id = ?",
                (name, description, habit_id),
            )
            return cursor.rowcount == 1

    def delete_habit(self, habit_id: int) -> bool:
        """Remove a habit and its completions and report whether it existed."""
        with self._connect() as connection:
            cursor = connection.execute("DELETE FROM habits WHERE id = ?", (habit_id,))
            return cursor.rowcount == 1

    def add_completion(
        self,
        habit_id: int,
        completion_date: date,
        logged_at: datetime,
        period_start: date,
    ) -> Completion:
        """Save a check-off or raise DuplicateCompletionError for an occupied period."""
        with self._connect() as connection:
            try:
                return _insert_completion(connection, habit_id, completion_date, logged_at, period_start)
            except sqlite3.IntegrityError as error:
                if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
                    raise DuplicateCompletionError("A completion already exists for this period.") from error
                raise

    def get_completion(self, habit_id: int, period_start: date) -> Completion | None:
        """Find the completion for one habit period."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM completions WHERE habit_id = ? AND period_start = ?",
                (habit_id, period_start.isoformat()),
            ).fetchone()
        if row is None:
            return None
        return _completion_from_row(row)

    def list_completions(self) -> list[Completion]:
        """Return saved check-offs ordered by the selected date and ID."""
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM completions ORDER BY completion_date, id").fetchall()
        return [_completion_from_row(row) for row in rows]

    def delete_completion(self, completion_id: int) -> bool:
        """Remove exactly the completion with this ID and report whether it existed."""
        with self._connect() as connection:
            cursor = connection.execute("DELETE FROM completions WHERE id = ?", (completion_id,))
            return cursor.rowcount == 1


def _insert_habit(
    connection: sqlite3.Connection,
    name: str,
    description: str | None,
    periodicity: Periodicity,
    created_at: datetime,
) -> Habit:
    """Insert a habit within the caller's transaction."""
    cursor = connection.execute(
        "INSERT INTO habits (name, description, periodicity, created_at) VALUES (?, ?, ?, ?)",
        (name, description, periodicity, created_at.isoformat()),
    )
    habit_id = cursor.lastrowid
    assert habit_id is not None
    return Habit(habit_id, name, description, periodicity, created_at)


def _insert_completion(
    connection: sqlite3.Connection,
    habit_id: int,
    completion_date: date,
    logged_at: datetime,
    period_start: date,
) -> Completion:
    """Insert a completion within the caller's transaction."""
    cursor = connection.execute(
        """INSERT INTO completions (habit_id, completion_date, logged_at, period_start)
           VALUES (?, ?, ?, ?)""",
        (habit_id, completion_date.isoformat(), logged_at.isoformat(), period_start.isoformat()),
    )
    completion_id = cursor.lastrowid
    assert completion_id is not None
    return Completion(completion_id, habit_id, completion_date, logged_at, period_start)


def _habit_from_row(row: sqlite3.Row) -> Habit:
    """Restore a habit from a SQLite row."""
    return Habit(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        periodicity=Periodicity(row["periodicity"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _completion_from_row(row: sqlite3.Row) -> Completion:
    """Restore a completion from a SQLite row."""
    return Completion(
        id=row["id"],
        habit_id=row["habit_id"],
        completion_date=date.fromisoformat(row["completion_date"]),
        logged_at=datetime.fromisoformat(row["logged_at"]),
        period_start=date.fromisoformat(row["period_start"]),
    )


def _seed_demo_data(connection: sqlite3.Connection) -> None:
    """Load the five habits and their November history within setup."""
    created_at = datetime(2026, 11, 2)
    for name, description, periodicity, days in _DEMO_HABITS:
        habit = _insert_habit(connection, name, description, periodicity, created_at)
        for day in days:
            completed_on = date(2026, 11, day)
            _insert_completion(
                connection,
                habit.id,
                completed_on,
                datetime.combine(completed_on, time(18)),
                habit.period_start_for(completed_on),
            )
