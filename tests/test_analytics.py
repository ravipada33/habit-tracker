"""Test pure analytics rules and the results from the shipped SQLite fixture."""

from datetime import date, datetime, time

import pytest

from habit_tracker.analytics import (
    filter_by_periodicity,
    list_tracked_habits,
    longest_streak_for_habit,
    longest_streak_overall,
)
from habit_tracker.models import Completion, Habit, Periodicity, Streak
from habit_tracker.storage import SQLiteStorage


@pytest.fixture
def demo_data(tmp_path):
    """Read the same November records the dashboard will show."""
    storage = SQLiteStorage(tmp_path / "habits.db")
    storage.initialize()
    return storage.list_habits(), storage.list_completions()


def _completions(habit: Habit, *days: date) -> list[Completion]:
    """Build small in-memory histories for edge cases."""
    return [
        Completion(
            id=habit.id * 100 + index,
            habit_id=habit.id,
            completion_date=day,
            logged_at=datetime.combine(day, time(18)),
            period_start=habit.period_start_for(day),
        )
        for index, day in enumerate(days, start=1)
    ]


def test_list_tracked_habits_returns_an_independent_list(demo_data):
    habits, _ = demo_data
    listed = list_tracked_habits(habits)

    assert listed == habits
    listed.clear()
    assert len(habits) == 5


def test_filter_by_periodicity_returns_matching_habits_in_order(demo_data):
    habits, _ = demo_data
    assert [habit.name for habit in filter_by_periodicity(habits, Periodicity.DAILY)] == [
        "Exercise",
        "Drink 3+ Liters of Water",
        "Reading",
        "Journaling",
    ]
    assert [habit.name for habit in filter_by_periodicity(habits, Periodicity.WEEKLY)] == [
        "Laundry",
    ]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Exercise", Streak(16, "day")),
        ("Drink 3+ Liters of Water", Streak(6, "day")),
        ("Reading", Streak(22, "day")),
        ("Journaling", Streak(4, "day")),
        ("Laundry", Streak(4, "week")),
    ],
)
def test_longest_streak_for_each_demo_habit(demo_data, name, expected):
    habits, history = demo_data
    habit = next(habit for habit in habits if habit.name == name)
    assert longest_streak_for_habit(habit, history) == expected


def test_reading_is_the_demo_habits_sole_overall_winner(demo_data):
    habits, history = demo_data
    reading = next(habit for habit in habits if habit.name == "Reading")
    assert longest_streak_overall(habits, history) == [(reading.id, Streak(22, "day"))]


def test_overall_returns_all_ties_using_period_count():
    created_at = datetime(2026, 11, 2)
    daily = Habit(1, "Read", None, Periodicity.DAILY, created_at)
    weekly = Habit(2, "Laundry", None, Periodicity.WEEKLY, created_at)
    history = [
        *_completions(daily, date(2026, 11, 2), date(2026, 11, 3)),
        *_completions(weekly, date(2026, 11, 8), date(2026, 11, 15)),
    ]

    assert longest_streak_overall([weekly, daily], history) == [
        (weekly.id, Streak(2, "week")),
        (daily.id, Streak(2, "day")),
    ]


def test_streak_ignores_duplicate_periods_and_handles_new_year():
    habit = Habit(1, "Laundry", None, Periodicity.WEEKLY, datetime(2026, 12, 1))
    history = _completions(
        habit, date(2027, 1, 18), date(2027, 1, 5), date(2027, 1, 1), date(2026, 12, 30)
    )
    original_order = history.copy()

    assert longest_streak_for_habit(habit, history) == Streak(2, "week")
    assert history == original_order


def test_empty_or_unrelated_history_has_no_winner():
    created_at = datetime(2026, 11, 2)
    daily = Habit(1, "Read", None, Periodicity.DAILY, created_at)
    weekly = Habit(2, "Laundry", None, Periodicity.WEEKLY, created_at)
    history = _completions(daily, date(2026, 11, 2))

    assert longest_streak_for_habit(daily, []) == Streak(0, "day")
    assert longest_streak_for_habit(weekly, history) == Streak(0, "week")
    assert longest_streak_overall([daily, weekly], []) == []
    assert longest_streak_overall([weekly], history) == []
    assert longest_streak_overall([], history) == []
