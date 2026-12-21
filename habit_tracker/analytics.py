"""Analyse habit records using pure functions over in-memory data."""

from collections.abc import Sequence
from datetime import date
from functools import reduce

from .models import Completion, Habit, Periodicity, Streak


Habits = Sequence[Habit]
History = Sequence[Completion]

# Last period, length of the current run, and length of the longest run.
_RunState = tuple[date | None, int, int]


def list_tracked_habits(habits: Habits) -> list[Habit]:
    """Return a new list of the tracked habits in the supplied order."""
    return list(habits)


def filter_by_periodicity(habits: Habits, periodicity: Periodicity) -> list[Habit]:
    """Return only habits with the requested periodicity."""
    return [habit for habit in habits if habit.periodicity == periodicity]


def longest_streak_for_habit(habit: Habit, history: History) -> Streak:
    """Count the longest run of consecutive completed periods for one habit."""
    daily = habit.periodicity == Periodicity.DAILY
    days_per_period = 1 if daily else 7
    periods = sorted({entry.period_start for entry in history if entry.habit_id == habit.id})

    def extend_run(state: _RunState, period: date) -> _RunState:
        """Continue the run across adjacent periods or start a new one."""
        previous, current, longest = state
        if previous is not None and (period - previous).days == days_per_period:
            current += 1
        else:
            current = 1
        return period, current, max(longest, current)

    _, _, longest = reduce(extend_run, periods, (None, 0, 0))
    return Streak(longest, "day" if daily else "week")


def longest_streak_overall(habits: Habits, history: History) -> list[tuple[int, Streak]]:
    """Return all habits tied for the largest positive period count."""
    results = [(habit.id, longest_streak_for_habit(habit, history)) for habit in habits]
    best_count = max((streak.count for _, streak in results), default=0)
    if best_count == 0:
        return []
    return [(habit_id, streak) for habit_id, streak in results if streak.count == best_count]
