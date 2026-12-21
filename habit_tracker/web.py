"""Flask routes and calendar presentation for the local habit tracker."""

import calendar
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from flask import Flask, Response, flash, redirect, render_template, request, session, url_for

from . import analytics
from .manager import HabitActionError, HabitManager
from .models import Completion, Habit, Periodicity, Streak
from .storage import SQLiteStorage


@dataclass(frozen=True)
class _Calendar:
    view: Literal["week", "month"]
    days: tuple[date, ...]
    previous: date | None
    following: date | None
    title: str


@dataclass(frozen=True)
class _Cell:
    day: date
    state: Literal["check", "undo", "complete", "disabled"]
    reason: str = ""
    completion_id: int | None = None


@dataclass(frozen=True)
class _Row:
    habit: Habit
    streak: Streak
    cells: list[_Cell]


def create_app(
    db_path: str | Path | None = None, *, clock: Callable[[], datetime] = datetime.now
) -> Flask:
    """Create the local app, with an optional database path and clock for tests."""
    instance_dir = Path(__file__).resolve().parents[1] / "instance"
    app = Flask(__name__, instance_path=str(instance_dir))
    app.config.from_mapping(SECRET_KEY=secrets.token_hex(32), SESSION_COOKIE_SAMESITE="Lax")
    storage = SQLiteStorage(db_path if db_path is not None else instance_dir / "habits.db")
    storage.initialize()
    manager = HabitManager(storage, clock=clock)
    app.add_template_filter(_streak_label, "streak_label")

    @app.context_processor
    def form_token():
        token = session.get("form_token")
        if token is None:
            token = secrets.token_urlsafe(32)
            session["form_token"] = token
        return {"form_token": token}

    @app.before_request
    def validate_form_token():
        if request.method == "POST":
            expected = session.get("form_token", "")
            submitted = request.form.get("form_token", "")
            if not expected or not secrets.compare_digest(expected.encode(), submitted.encode()):
                raise HabitActionError("This form has expired. Please try again.")

    @app.errorhandler(HabitActionError)
    def action_error(error: HabitActionError):
        return _return_to_calendar(str(error), "error")

    @app.get("/")
    def dashboard():
        now = clock().date()
        selected = _navigation_date(request.args.get("date")) or now
        window = _calendar_for(selected, _view(request.args.get("view")))
        rows = _calendar_rows(manager.list_habits(), manager.list_completions(), window.days, now)
        return render_template("dashboard.html", window=window, selected=selected, today=now, rows=rows)

    @app.get("/analytics")
    def statistics():
        selected = request.args.get("periodicity", "all")
        if selected not in ("all", "daily", "weekly"):
            flash("Choose All, Daily, or Weekly.", "error")
            selected = "all"
        habits = analytics.list_tracked_habits(manager.list_habits())
        history = manager.list_completions()
        listed = habits
        if selected != "all":
            listed = analytics.filter_by_periodicity(habits, Periodicity(selected))
        rows = [(habit, analytics.longest_streak_for_habit(habit, history)) for habit in listed]
        overall = analytics.longest_streak_overall(habits, history)
        by_id = {habit.id: habit for habit in habits}
        leaders = [(by_id[habit_id], streak) for habit_id, streak in overall]
        return render_template("analytics.html", selected=selected, rows=rows, leaders=leaders)

    @app.post("/habits")
    def add_habit():
        manager.create_habit(
            request.form.get("name", ""),
            request.form.get("description"),
            request.form.get("periodicity", ""),
        )
        return _return_to_calendar("Habit added.", "success")

    @app.post("/habits/<int:habit_id>/edit")
    def edit_habit(habit_id: int):
        manager.edit_habit(
            _record_id(habit_id),
            request.form.get("name", ""),
            request.form.get("description"),
            periodicity=request.form.get("periodicity"),
        )
        return _return_to_calendar("Habit updated.", "success")

    @app.post("/habits/<int:habit_id>/delete")
    def delete_habit(habit_id: int):
        manager.delete_habit(_record_id(habit_id))
        return _return_to_calendar("Habit deleted.", "success")

    @app.post("/habits/<int:habit_id>/check-off")
    def check_off(habit_id: int):
        manager.check_off(_record_id(habit_id), _form_day())
        return _return_to_calendar("Habit checked off.", "success")

    @app.post("/habits/<int:habit_id>/undo")
    def undo(habit_id: int):
        try:
            completion_id = _record_id(int(request.form.get("completion_id", "")))
        except ValueError as error:
            raise HabitActionError("The selected check-off could not be found.") from error
        manager.undo(_record_id(habit_id), _form_day(), completion_id=completion_id)
        return _return_to_calendar("Check-off undone.", "success")

    return app


def _view(value: str | None) -> Literal["week", "month"]:
    return "month" if value == "month" else "week"


def _navigation_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _form_day() -> date:
    day = _navigation_date(request.form.get("day"))
    if day is None:
        raise HabitActionError("Choose a valid calendar date.")
    return day


def _record_id(value: int) -> int:
    if not 0 < value <= 2**63 - 1:
        raise HabitActionError("The selected record could not be found.")
    return value


def _return_to_calendar(message: str, category: str) -> Response:
    flash(message, category)
    view = _view(request.form.get("view"))
    day = _navigation_date(request.form.get("date"))
    return redirect(url_for("dashboard", view=view, date=day.isoformat() if day else None), code=303)


def _calendar_for(selected: date, view: Literal["week", "month"]) -> _Calendar:
    if view == "month":
        first = selected.replace(day=1)
        last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
        previous = (first - timedelta(days=1)).replace(day=1) if first > date.min else None
        title = first.strftime("%B %Y")
    else:
        first = selected - timedelta(days=selected.weekday())
        last = first + timedelta(days=min(6, (date.max - first).days))
        previous = first - timedelta(weeks=1) if first > date.min else None
        title = _week_title(first, last)

    days = tuple(first + timedelta(days=index) for index in range((last - first).days + 1))
    following = last + timedelta(days=1) if last < date.max else None
    return _Calendar(view, days, previous, following, title)


def _week_title(first: date, last: date) -> str:
    if first.year != last.year:
        return f"{first:%b} {first.day}, {first.year} – {last:%b} {last.day}, {last.year}"
    if first.month != last.month:
        return f"{first:%b} {first.day} – {last:%b} {last.day}, {last.year}"
    return f"{first:%b} {first.day}–{last.day}, {last.year}"


def _calendar_rows(
    habits: Sequence[Habit], history: Sequence[Completion], days: Sequence[date], today: date
) -> list[_Row]:
    by_period = {(entry.habit_id, entry.period_start): entry for entry in history}
    return [
        _Row(
            habit,
            analytics.longest_streak_for_habit(habit, history),
            [
                _calendar_cell(habit, day, today, by_period.get((habit.id, habit.period_start_for(day))))
                for day in days
            ],
        )
        for habit in habits
    ]


def _calendar_cell(habit: Habit, day: date, today: date, entry: Completion | None) -> _Cell:
    eligible = habit.is_eligible_on(day, today)
    if entry is not None:
        if entry.completion_date != day:
            return _Cell(day, "disabled", "Already checked off this week")
        if eligible:
            return _Cell(day, "undo", completion_id=entry.id)
        return _Cell(day, "complete", "Completed; the undo window has closed")
    if eligible:
        return _Cell(day, "check")
    if day > today:
        return _Cell(day, "disabled", "This date is in the future")
    if day < habit.created_at.date():
        return _Cell(day, "disabled", "This habit had not been created")
    return _Cell(day, "disabled", "The seven-day check-off window has closed")


def _streak_label(streak: Streak) -> str:
    suffix = "" if streak.count == 1 else "s"
    return f"{streak.count} {streak.unit}{suffix}"
