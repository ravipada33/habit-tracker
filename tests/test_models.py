"""Test the calendar boundaries shared by the dashboard and habit management."""

from datetime import date, datetime

import pytest

from habit_tracker.models import Completion, Habit, Periodicity


def test_daily_period_is_the_selected_date():
    habit = Habit(1, "Reading", None, Periodicity.DAILY, datetime(2026, 12, 1))
    selected = date(2026, 12, 5)
    assert habit.period_start_for(selected) == selected


@pytest.mark.parametrize(
    ("selected", "monday"),
    [
        (date(2026, 12, 2), date(2026, 11, 30)),
        (date(2027, 1, 3), date(2026, 12, 28)),
        (date(2027, 1, 4), date(2027, 1, 4)),
    ],
)
def test_weekly_period_starts_on_monday(selected, monday):
    habit = Habit(1, "Laundry", None, Periodicity.WEEKLY, datetime(2026, 11, 1))
    assert habit.period_start_for(selected) == monday


@pytest.mark.parametrize(
    ("selected", "eligible"),
    [
        (date(2026, 12, 10), True),
        (date(2026, 12, 3), True),
        (date(2026, 12, 2), False),
        (date(2026, 12, 11), False),
    ],
)
def test_check_off_window_has_inclusive_bounds(selected, eligible):
    habit = Habit(1, "Reading", None, Periodicity.DAILY, datetime(2026, 12, 1))
    assert habit.is_eligible_on(selected, today=date(2026, 12, 10)) is eligible


def test_weekly_eligibility_starts_on_the_habits_creation_date():
    habit = Habit(1, "Laundry", None, Periodicity.WEEKLY, datetime(2026, 12, 2, 14))
    today = date(2026, 12, 3)
    assert habit.period_start_for(date(2026, 12, 2)) == date(2026, 11, 30)
    assert habit.is_eligible_on(date(2026, 12, 2), today)
    assert not habit.is_eligible_on(date(2026, 12, 1), today)


def test_weekly_completion_window_uses_the_saved_day():
    habit = Habit(1, "Laundry", None, Periodicity.WEEKLY, datetime(2026, 11, 2))
    sunday = date(2026, 11, 29)
    completion = Completion(
        id=1,
        habit_id=habit.id,
        completion_date=sunday,
        logged_at=datetime(2026, 12, 1, 9),
        period_start=habit.period_start_for(sunday),
    )
    assert completion.period_start == date(2026, 11, 23)
    assert not habit.is_eligible_on(completion.period_start, today=date(2026, 12, 6))
    assert habit.is_eligible_on(completion.completion_date, today=date(2026, 12, 6))
    assert not habit.is_eligible_on(completion.completion_date, today=date(2026, 12, 7))
