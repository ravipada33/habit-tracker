"""Verify SQLite persistence, constraints, and the November demo history."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime

import pytest

from habit_tracker import storage as storage_module
from habit_tracker.models import Habit, Periodicity
from habit_tracker.storage import DuplicateCompletionError, SQLiteStorage


@pytest.fixture
def storage(tmp_path):
    database = SQLiteStorage(tmp_path / "habits.db")
    database.initialize(seed_demo=False)
    return database


def test_habit_crud_persists_after_reconnect(storage):
    created_at = datetime(2026, 12, 1, 13, 30)
    habit = storage.create_habit("Walk", None, Periodicity.DAILY, created_at)
    assert storage.get_habit(habit.id) == habit

    assert storage.update_habit(habit.id, "Morning walk", "Walk before breakfast.")
    reopened = SQLiteStorage(storage.path)
    reopened.initialize()
    edited = Habit(habit.id, "Morning walk", "Walk before breakfast.", Periodicity.DAILY, created_at)
    assert reopened.list_habits() == [edited]

    assert reopened.delete_habit(habit.id)
    assert storage.get_habit(habit.id) is None
    assert not reopened.delete_habit(habit.id)
    assert not reopened.update_habit(habit.id, "Missing habit", None)


def test_completion_round_trips_selected_date_entry_time_and_period(storage):
    habit = storage.create_habit("Laundry", None, Periodicity.WEEKLY, datetime(2026, 11, 2))
    selected = date(2026, 11, 29)
    entered_at = datetime(2026, 12, 1, 18)
    period = habit.period_start_for(selected)
    completion = storage.add_completion(habit.id, selected, entered_at, period)

    reopened = SQLiteStorage(storage.path)
    assert reopened.get_completion(habit.id, period) == completion
    with closing(sqlite3.connect(storage.path)) as connection:
        persisted = connection.execute(
            "SELECT completion_date, logged_at, period_start FROM completions WHERE id = ?",
            (completion.id,),
        ).fetchone()
    assert persisted == ("2026-11-29", "2026-12-01T18:00:00", "2026-11-23")


def test_duplicate_check_off_preserves_original_completion(storage):
    habit = storage.create_habit("Laundry", None, Periodicity.WEEKLY, datetime(2026, 11, 2))
    monday = date(2026, 11, 23)
    sunday = date(2026, 11, 29)
    original = storage.add_completion(habit.id, monday, datetime(2026, 11, 23, 18), monday)

    with pytest.raises(DuplicateCompletionError):
        storage.add_completion(habit.id, sunday, datetime(2026, 11, 29, 18), monday)

    assert storage.list_completions() == [original]


def test_delete_completion_preserves_other_habit_and_allows_new_check_off(storage):
    done_on = date(2026, 12, 1)
    happened_at = datetime(2026, 12, 1, 18)
    first = storage.create_habit("Walk", None, Periodicity.DAILY, happened_at)
    second = storage.create_habit("Read", None, Periodicity.DAILY, happened_at)
    removed = storage.add_completion(first.id, done_on, happened_at, done_on)
    kept = storage.add_completion(second.id, done_on, happened_at, done_on)

    assert storage.delete_completion(removed.id)
    assert storage.get_completion(first.id, done_on) is None
    assert not storage.delete_completion(removed.id)
    assert storage.list_completions() == [kept]

    replacement = storage.add_completion(first.id, done_on, happened_at, done_on)
    assert replacement.id != removed.id
    assert not storage.delete_completion(removed.id)
    assert storage.list_completions() == [kept, replacement]


def test_foreign_keys_reject_orphans_and_cascade_delete(storage):
    selected = date(2026, 12, 1)
    entered_at = datetime(2026, 12, 1, 18)
    habit = storage.create_habit("Walk", None, Periodicity.DAILY, entered_at)
    storage.add_completion(habit.id, selected, entered_at, selected)

    assert storage.delete_habit(habit.id)
    assert storage.list_completions() == []

    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
        storage.add_completion(habit.id, selected, entered_at, selected)


def test_database_rejects_an_unsupported_periodicity(storage):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        storage.create_habit("Walk", None, "monthly", datetime(2026, 12, 1))
    assert storage.list_habits() == []


def test_november_fixture_contains_the_planned_habits_and_check_offs(tmp_path):
    database = SQLiteStorage(tmp_path / "habits.db")
    database.initialize()

    demo_habits = database.list_habits()
    history = database.list_completions()
    assert [(habit.name, habit.periodicity) for habit in demo_habits] == [
        ("Exercise", Periodicity.DAILY),
        ("Drink 3+ Liters of Water", Periodicity.DAILY),
        ("Reading", Periodicity.DAILY),
        ("Journaling", Periodicity.DAILY),
        ("Laundry", Periodicity.WEEKLY),
    ]
    assert all(habit.created_at == datetime(2026, 11, 2) for habit in demo_habits)
    assert all(date(2026, 11, 2) <= entry.completion_date <= date(2026, 11, 29) for entry in history)
    days_by_habit = {
        habit.name: [entry.completion_date.day for entry in history if entry.habit_id == habit.id]
        for habit in demo_habits
    }
    assert days_by_habit == {
        "Exercise": [*range(2, 18), *range(20, 25)],
        "Drink 3+ Liters of Water": [*range(2, 8), *range(16, 20)],
        "Reading": list(range(2, 24)),
        "Journaling": [9, 10, 11, 12],
        "Laundry": [8, 15, 22, 29],
    }
    laundry = demo_habits[-1]
    assert [entry.period_start for entry in history if entry.habit_id == laundry.id] == [
        date(2026, 11, 2),
        date(2026, 11, 9),
        date(2026, 11, 16),
        date(2026, 11, 23),
    ]


def test_deleted_demo_habits_stay_deleted_after_reopen(tmp_path):
    database = SQLiteStorage(tmp_path / "habits.db")
    database.initialize()
    seeded = database.list_habits()
    assert len(seeded) == 5

    for habit in seeded:
        assert database.delete_habit(habit.id)

    reopened = SQLiteStorage(database.path)
    reopened.initialize()
    assert reopened.list_habits() == []
    assert reopened.list_completions() == []


def test_initialization_rolls_back_schema_and_data_on_failure(tmp_path, monkeypatch):
    database = SQLiteStorage(tmp_path / "instance" / "habits.db")
    seed_demo = storage_module._seed_demo_data

    def fail_after_seed(connection):
        seed_demo(connection)
        raise RuntimeError("Interrupted initialization")

    with monkeypatch.context() as patch:
        patch.setattr(storage_module, "_seed_demo_data", fail_after_seed)
        with pytest.raises(RuntimeError, match="Interrupted initialization"):
            database.initialize()

    database.initialize()
    assert len(database.list_habits()) == 5
    assert len(database.list_completions()) == 61


def test_simultaneous_initialization_seeds_once(tmp_path):
    database = SQLiteStorage(tmp_path / "habits.db")
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(database.initialize)
        second = executor.submit(database.initialize)
        first.result()
        second.result()

    assert len(database.list_habits()) == 5
    assert len(database.list_completions()) == 61
