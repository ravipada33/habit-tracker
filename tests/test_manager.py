"""Exercise the rules used by the dashboard through the real SQLite storage."""

from datetime import date, datetime, time

import pytest

from habit_tracker.manager import HabitActionError, HabitManager, HabitNotFoundError
from habit_tracker.models import Periodicity
from habit_tracker.storage import SQLiteStorage


@pytest.fixture
def storage(tmp_path):
    database = SQLiteStorage(tmp_path / "habits.db")
    database.initialize(seed_demo=False)
    return database


@pytest.fixture
def manager(storage):
    return HabitManager(storage, clock=lambda: datetime(2026, 12, 6, 18))


def test_create_and_read_habit(manager):
    habit = manager.create_habit("  Practice Python  ", "  Study for 15 minutes.  ", "daily")

    assert habit.name == "Practice Python"
    assert habit.description == "Study for 15 minutes."
    assert habit.periodicity is Periodicity.DAILY
    assert habit.created_at == datetime(2026, 12, 6, 18)
    assert manager.get_habit(habit.id) == habit
    assert manager.list_habits() == [habit]


@pytest.mark.parametrize(
    ("name", "periodicity", "message"),
    [(" \t ", "daily", "Enter a habit name"), ("Python", "monthly", "daily or weekly")],
)
def test_invalid_habit_create_leaves_storage_empty(manager, name, periodicity, message):
    with pytest.raises(HabitActionError, match=message):
        manager.create_habit(name, None, periodicity)
    assert manager.list_habits() == []


def test_edit_updates_details_and_preserves_schedule_and_check_offs(manager):
    habit = manager.create_habit("Laundry", "Wash clothes.", Periodicity.WEEKLY)
    tick = manager.check_off(habit.id, date(2026, 12, 6))

    edited = manager.edit_habit(habit.id, "  Laundry day ", "  ", periodicity="weekly")
    assert edited.name == "Laundry day"
    assert edited.description is None
    assert edited.periodicity is Periodicity.WEEKLY
    assert edited.created_at == habit.created_at
    assert manager.get_habit(habit.id) == edited
    assert manager.list_completions() == [tick]


@pytest.mark.parametrize(
    ("name", "periodicity", "message"),
    [
        (" ", None, "Enter a habit name"),
        ("New name", "weekly", "schedule is fixed"),
        ("New name", "monthly", "daily or weekly"),
    ],
)
def test_invalid_edit_preserves_the_original_habit(manager, name, periodicity, message):
    habit = manager.create_habit("Read", None, Periodicity.DAILY)
    with pytest.raises(HabitActionError, match=message):
        manager.edit_habit(habit.id, name, None, periodicity=periodicity)
    assert manager.get_habit(habit.id) == habit


def test_delete_removes_habit_and_its_check_offs(manager):
    habit = manager.create_habit("Walk", None, Periodicity.DAILY)
    manager.check_off(habit.id, date(2026, 12, 6))

    manager.delete_habit(habit.id)
    assert manager.list_habits() == []
    assert manager.list_completions() == []


def test_missing_habit_ids_fail_cleanly(manager):
    day = date(2026, 12, 6)
    with pytest.raises(HabitNotFoundError):
        manager.get_habit(999)
    with pytest.raises(HabitNotFoundError):
        manager.edit_habit(999, "Walk", None)
    with pytest.raises(HabitNotFoundError):
        manager.delete_habit(999)
    with pytest.raises(HabitNotFoundError):
        manager.check_off(999, day)
    with pytest.raises(HabitNotFoundError):
        manager.undo(999, day, completion_id=1)


def test_check_off_exactly_seven_days_back_keeps_both_dates(manager, storage):
    habit = storage.create_habit("Read", None, Periodicity.DAILY, datetime(2026, 11, 2))
    day = date(2026, 11, 29)
    tick = manager.check_off(habit.id, day)

    assert tick.completion_date == day
    assert tick.period_start == day
    assert tick.logged_at == datetime(2026, 12, 6, 18)
    today_tick = manager.check_off(habit.id, date(2026, 12, 6))
    assert manager.list_completions() == [tick, today_tick]


@pytest.mark.parametrize(
    ("created", "selected"),
    [
        (date(2026, 11, 2), date(2026, 12, 7)),
        (date(2026, 11, 2), date(2026, 11, 28)),
        (date(2026, 12, 1), date(2026, 11, 30)),
    ],
    ids=["future", "eight-days-back", "before-creation"],
)
def test_check_off_rejects_ineligible_dates(manager, storage, created, selected):
    created_at = datetime.combine(created, time.min)
    habit = storage.create_habit("Read", None, Periodicity.DAILY, created_at)

    with pytest.raises(HabitActionError, match="previous seven days"):
        manager.check_off(habit.id, selected)
    assert manager.list_completions() == []


def test_repeated_daily_check_off_leaves_original_tick(manager):
    habit = manager.create_habit("Read", None, Periodicity.DAILY)
    day = date(2026, 12, 6)
    tick = manager.check_off(habit.id, day)

    with pytest.raises(HabitActionError, match="Read is already checked off for this day"):
        manager.check_off(habit.id, day)
    assert manager.list_completions() == [tick]


def test_weekly_duplicate_on_another_day_leaves_original_tick(manager, storage):
    habit = storage.create_habit("Laundry", None, Periodicity.WEEKLY, datetime(2026, 11, 1))
    tick = manager.check_off(habit.id, date(2026, 12, 2))
    assert tick.period_start == date(2026, 11, 30)

    with pytest.raises(HabitActionError, match="Laundry is already checked off for this week"):
        manager.check_off(habit.id, date(2026, 12, 6))
    assert manager.list_completions() == [tick]


def test_weekly_undo_uses_saved_sunday_even_when_monday_is_too_old(manager, storage):
    habit = storage.create_habit("Laundry", None, Periodicity.WEEKLY, datetime(2026, 11, 1))
    sunday = date(2026, 11, 29)
    tick = manager.check_off(habit.id, sunday)
    assert tick.period_start == date(2026, 11, 23)

    removed = manager.undo(habit.id, tick.period_start, completion_id=tick.id)
    assert removed == tick
    assert manager.list_completions() == []


def test_undo_rejects_saved_completion_at_eight_days(manager, storage):
    habit = storage.create_habit("Laundry", None, Periodicity.WEEKLY, datetime(2026, 11, 1))
    tick = manager.check_off(habit.id, date(2026, 11, 29))
    tomorrow = HabitManager(storage, clock=lambda: datetime(2026, 12, 7, 18))

    with pytest.raises(HabitActionError, match="within seven days"):
        tomorrow.undo(habit.id, tick.completion_date, completion_id=tick.id)
    assert manager.list_completions() == [tick]


def test_stale_undo_cannot_remove_a_replacement_tick(manager):
    habit = manager.create_habit("Read", None, Periodicity.DAILY)
    day = date(2026, 12, 6)
    first = manager.check_off(habit.id, day)
    manager.undo(habit.id, day, completion_id=first.id)
    replacement = manager.check_off(habit.id, day)

    with pytest.raises(HabitActionError, match="no longer available"):
        manager.undo(habit.id, day, completion_id=first.id)
    assert manager.list_completions() == [replacement]


def test_check_off_reports_habit_deleted_before_saving(manager, storage, monkeypatch):
    habit = manager.create_habit("Read", None, Periodicity.DAILY)
    insert_completion = storage.add_completion

    def delete_then_insert(habit_id, completion_date, logged_at, period_start):
        storage.delete_habit(habit_id)
        return insert_completion(habit_id, completion_date, logged_at, period_start)

    monkeypatch.setattr(storage, "add_completion", delete_then_insert)
    with pytest.raises(HabitNotFoundError):
        manager.check_off(habit.id, date(2026, 12, 6))
    assert manager.list_completions() == []
