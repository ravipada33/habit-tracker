"""Represent habits and completions and apply the calendar rules."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Literal


class Periodicity(StrEnum):
    """Supported schedules for a habit."""

    DAILY = "daily"
    WEEKLY = "weekly"


@dataclass(frozen=True)
class Habit:
    """A habit with a fixed periodicity and a local creation timestamp."""

    id: int
    name: str
    description: str | None
    periodicity: Periodicity
    created_at: datetime

    def period_start_for(self, day: date) -> date:
        """Return the selected day or the Monday of its week."""
        if self.periodicity == Periodicity.WEEKLY:
            return day - timedelta(days=day.weekday())
        return day

    def is_eligible_on(self, day: date, today: date) -> bool:
        """Allow today and the previous seven days, starting at creation."""
        earliest = max(self.created_at.date(), today - timedelta(days=7))
        return earliest <= day <= today


@dataclass(frozen=True)
class Completion:
    """A check-off with a selected local date and a separate entry timestamp."""

    id: int
    habit_id: int
    completion_date: date
    logged_at: datetime
    period_start: date


@dataclass(frozen=True)
class Streak:
    """A count of consecutive completed days or weeks."""

    count: int
    unit: Literal["day", "week"]
