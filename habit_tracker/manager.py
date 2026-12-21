"""Apply habit rules to actions before writing them to storage."""

import sqlite3
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime

from .models import Completion, Habit, Periodicity
from .storage import DuplicateCompletionError, SQLiteStorage


class HabitActionError(ValueError):
    """An action failed with a message suitable for the user."""


class HabitNotFoundError(HabitActionError):
    """The selected habit no longer exists."""


class HabitManager:
    """Coordinate validated habit and completion actions."""

    def __init__(
        self,
        storage: SQLiteStorage,
        *,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._storage = storage
        self._clock = clock

    def list_habits(self) -> list[Habit]:
        """Return the tracked habits in creation order."""
        return self._storage.list_habits()

    def get_habit(self, habit_id: int) -> Habit:
        """Return a habit or report that the selected ID is missing."""
        habit = self._storage.get_habit(habit_id)
        if habit is None:
            raise HabitNotFoundError("This habit could not be found.")
        return habit

    def list_completions(self) -> list[Completion]:
        """Return the saved check-offs for the calendar and analytics."""
        return self._storage.list_completions()

    def create_habit(
        self,
        name: str,
        description: str | None,
        periodicity: Periodicity | str,
    ) -> Habit:
        """Validate and save a new daily or weekly habit."""
        name, description = _clean_details(name, description)
        interval = _parse_periodicity(periodicity)
        return self._storage.create_habit(name, description, interval, self._clock())

    def edit_habit(
        self,
        habit_id: int,
        name: str,
        description: str | None,
        *,
        periodicity: Periodicity | str | None = None,
    ) -> Habit:
        """Update a habit's name and description while preserving its schedule."""
        habit = self.get_habit(habit_id)
        name, description = _clean_details(name, description)
        if periodicity is not None and _parse_periodicity(periodicity) != habit.periodicity:
            raise HabitActionError("The schedule is fixed after the habit is created.")
        if not self._storage.update_habit(habit_id, name, description):
            raise HabitNotFoundError("This habit could not be found.")
        return replace(habit, name=name, description=description)

    def delete_habit(self, habit_id: int) -> None:
        """Delete a habit and the check-offs that belong to it."""
        if not self._storage.delete_habit(habit_id):
            raise HabitNotFoundError("This habit could not be found.")

    def check_off(self, habit_id: int, day: date) -> Completion:
        """Record one check-off for the selected date's habit period."""
        habit = self.get_habit(habit_id)
        now = self._clock()
        if not habit.is_eligible_on(day, now.date()):
            raise HabitActionError(
                "Choose today or one of the previous seven days, on or after the habit was created."
            )

        period_start = habit.period_start_for(day)
        try:
            return self._storage.add_completion(habit_id, day, now, period_start)
        except DuplicateCompletionError as error:
            period = "week" if habit.periodicity == Periodicity.WEEKLY else "day"
            raise HabitActionError(
                f"{habit.name} is already checked off for this {period}."
            ) from error
        except sqlite3.IntegrityError as error:
            if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
                raise HabitNotFoundError("This habit could not be found.") from error
            raise

    def undo(self, habit_id: int, day: date, *, completion_id: int) -> Completion:
        """Undo the displayed check-off if its saved date is still eligible."""
        habit = self.get_habit(habit_id)
        completion = self._storage.get_completion(habit_id, habit.period_start_for(day))
        if completion is None or completion.id != completion_id:
            raise HabitActionError("That check-off is no longer available.")
        if not habit.is_eligible_on(completion.completion_date, self._clock().date()):
            raise HabitActionError("You can undo a check-off within seven days of its completion date.")
        if not self._storage.delete_completion(completion.id):
            raise HabitActionError("That check-off is no longer available.")
        return completion


def _clean_details(name: str, description: str | None) -> tuple[str, str | None]:
    """Trim habit fields and require a name."""
    name = name.strip()
    if not name:
        raise HabitActionError("Enter a habit name.")
    return name, (description or "").strip() or None


def _parse_periodicity(value: Periodicity | str) -> Periodicity:
    """Convert a submitted schedule to a supported periodicity."""
    try:
        return Periodicity(value)
    except ValueError as error:
        raise HabitActionError("Choose a daily or weekly schedule.") from error
