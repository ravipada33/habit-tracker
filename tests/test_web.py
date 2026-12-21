"""Run the Flask dashboard and its form actions against an isolated database."""

import re
from datetime import date, datetime

import pytest

from habit_tracker.models import Periodicity
from habit_tracker.storage import SQLiteStorage
from habit_tracker.web import create_app


@pytest.fixture
def web(tmp_path):
    db_path = tmp_path / "instance" / "habits.db"
    app = create_app(db_path, clock=lambda: datetime(2026, 12, 8, 18))
    app.config["TESTING"] = True
    client = app.test_client()
    client.get("/")
    return client, SQLiteStorage(db_path)


def _post(client, path, **fields):
    """Submit a form with the token issued for this browser session."""
    with client.session_transaction() as browser_session:
        token = browser_session["form_token"]
    return client.post(path, data={**fields, "form_token": token}, follow_redirects=True)


def _habit_row(html, habit_id):
    """Read the calendar row for one habit."""
    return re.search(rf'<tr id="habit-{habit_id}">(.*?)</tr>', html, re.DOTALL).group(1)


def test_default_week_shows_today_and_streaks(web):
    client, _ = web
    page = client.get("/")
    assert page.status_code == 200
    html = page.text
    assert "Dec 7–13, 2026" in html
    assert len(re.findall(r'data-date="', html)) == 7
    assert 'data-date="2026-12-08" aria-label="Tuesday, 08 December 2026, today"' in html
    assert "Check-offs for Dec 7–13, 2026" in html
    assert "Reading" in html and "22 days" in html
    assert "Laundry" in html and "4 weeks" in html
    assert client.get("/static/style.css").status_code == 200
    assert client.get("/static/dialogs.js").status_code == 200


def test_november_month_shows_demo_check_offs_and_date_navigation(web):
    client, storage = web
    html = client.get("/?view=month&date=2026-11-18").text
    assert "November 2026" in html
    assert len(re.findall(r'data-date="', html)) == 30
    assert 'href="/?view=month&amp;date=2026-10-01"' in html
    assert 'href="/?view=month&amp;date=2026-12-01"' in html
    reading = next(habit for habit in storage.list_habits() if habit.name == "Reading")
    row = _habit_row(html, reading.id)
    assert 'data-day="2026-11-23" data-state="complete"' in row
    assert 'data-day="2026-11-24" data-state="disabled"' in row


@pytest.mark.parametrize("view", ["week", "month"])
@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31"])
def test_calendar_handles_supported_date_bounds(web, view, day):
    client, _ = web
    assert client.get(f"/?view={view}&date={day}").status_code == 200


def test_invalid_calendar_query_falls_back_to_current_week(web):
    client, _ = web
    page = client.get("/?view=year&date=2026-02-31")
    assert page.status_code == 200
    assert "Dec 7–13, 2026" in page.text


def test_create_edit_and_delete_flows_keep_the_calendar_view(web):
    client, storage = web
    calendar = {"view": "month", "date": "2026-12-08"}
    created = _post(client, "/habits", name="Walk & stretch", periodicity="daily", **calendar)
    assert created.status_code == 200
    assert created.request.args["view"] == "month"
    assert created.request.args["date"] == "2026-12-08"
    assert "Habit added." in created.text
    assert "Walk &amp; stretch" in created.text
    habit = next(habit for habit in storage.list_habits() if habit.name == "Walk & stretch")

    edited = _post(client, f"/habits/{habit.id}/edit", name="Morning walk", description="Walk to the park.", **calendar)
    assert "Habit updated." in edited.text
    assert "Walk to the park." in edited.text
    assert storage.get_habit(habit.id).periodicity is Periodicity.DAILY

    deleted = _post(client, f"/habits/{habit.id}/delete", **calendar)
    assert "Habit deleted." in deleted.text
    assert f'id="habit-{habit.id}"' not in deleted.text
    assert storage.get_habit(habit.id) is None


def test_weekly_check_off_disables_other_cells_and_undo_reopens_them(web):
    client, storage = web
    laundry = next(habit for habit in storage.list_habits() if habit.periodicity is Periodicity.WEEKLY)
    checked = _post(client, f"/habits/{laundry.id}/check-off", day="2026-12-07")
    assert "Habit checked off." in checked.text
    row = _habit_row(checked.text, laundry.id)
    assert 'data-day="2026-12-07" data-state="undo"' in row
    assert 'data-day="2026-12-08" data-state="disabled"' in row
    tick = storage.get_completion(laundry.id, date(2026, 12, 7))

    repeated = _post(client, f"/habits/{laundry.id}/check-off", day="2026-12-08")
    assert "Laundry is already checked off for this week." in repeated.text
    assert storage.get_completion(laundry.id, date(2026, 12, 7)) == tick

    undone = _post(client, f"/habits/{laundry.id}/undo", day="2026-12-07", completion_id=str(tick.id))
    assert "Check-off undone." in undone.text
    assert 'data-day="2026-12-08" data-state="check"' in _habit_row(undone.text, laundry.id)
    assert storage.get_completion(laundry.id, date(2026, 12, 7)) is None


def test_expired_demo_tick_stays_checked_without_an_undo_button(web):
    client, storage = web
    laundry = next(habit for habit in storage.list_habits() if habit.periodicity is Periodicity.WEEKLY)
    tick = storage.get_completion(laundry.id, date(2026, 11, 23))
    response = _post(client, f"/habits/{laundry.id}/undo", day="2026-11-29", completion_id=str(tick.id), view="month", date="2026-11-01")
    assert "within seven days" in response.text
    assert 'data-day="2026-11-29" data-state="complete"' in _habit_row(response.text, laundry.id)
    assert storage.get_completion(laundry.id, date(2026, 11, 23)) == tick


@pytest.mark.parametrize(
    ("path", "fields", "message"),
    [
        ("/habits", {"name": " ", "periodicity": "daily"}, "Enter a habit name."),
        ("/habits", {"name": "Read", "periodicity": "month"}, "daily or weekly schedule"),
        ("/habits/1/edit", {"name": "Exercise", "periodicity": "weekly"}, "schedule is fixed"),
        ("/habits/999/delete", {}, "habit could not be found"),
        ("/habits/99999999999999999999/delete", {}, "record could not be found"),
        ("/habits/1/check-off", {"day": "2026-02-31"}, "Choose a valid calendar date"),
        ("/habits/1/check-off", {"day": "2026-12-09"}, "previous seven days"),
        ("/habits/1/undo", {"day": "2026-12-08", "completion_id": "invalid"}, "check-off could not be found"),
    ],
)
def test_invalid_actions_flash_a_message_and_leave_data_alone(web, path, fields, message):
    client, storage = web
    original = storage.list_habits(), storage.list_completions()
    response = _post(client, path, **fields)
    assert response.status_code == 200
    assert message in response.text
    assert (storage.list_habits(), storage.list_completions()) == original


@pytest.mark.parametrize("token", [None, "wrong-token", "ä"])
def test_post_requires_the_token_from_the_current_session(web, token):
    client, storage = web
    form = {"name": "New habit", "periodicity": "daily"}
    if token is not None:
        form["form_token"] = token
    response = client.post("/habits", data=form, follow_redirects=True)
    assert response.status_code == 200
    assert "This form has expired" in response.text
    assert len(storage.list_habits()) == 5
    assert client.get("/habits/1/delete").status_code == 405


def test_analytics_filter_preserves_the_overall_leader(web):
    client, storage = web
    ids = {habit.name: habit.id for habit in storage.list_habits()}
    daily = client.get("/analytics?periodicity=daily")
    weekly = client.get("/analytics?periodicity=weekly")
    assert daily.status_code == weekly.status_code == 200
    assert f'id="stat-{ids["Reading"]}"' in daily.text
    assert f'id="stat-{ids["Laundry"]}"' not in daily.text
    assert f'id="stat-{ids["Reading"]}"' not in weekly.text
    assert f'id="stat-{ids["Laundry"]}"' in weekly.text
    assert "22 days" in weekly.text and "Reading" in weekly.text
    assert "Choose All, Daily, or Weekly." in client.get("/analytics?periodicity=yearly").text


def test_empty_dashboard_and_analytics_then_tied_leaders(web):
    client, storage = web
    for habit in storage.list_habits():
        storage.delete_habit(habit.id)
    assert "Add your first habit" in client.get("/").text
    assert "No streak yet." in client.get("/analytics").text
    assert "No weekly habits yet." in client.get("/analytics?periodicity=weekly").text

    now = datetime(2026, 12, 8, 18)
    for name in ("Stretch", "Guitar"):
        habit = storage.create_habit(name, None, Periodicity.DAILY, now)
        storage.add_completion(habit.id, now.date(), now, now.date())
    leaders = client.get("/analytics").text.split('class="leaders"', 1)[1].split("</ul>", 1)[0]
    assert "Stretch" in leaders and "Guitar" in leaders
    assert leaders.count('class="leader-value">1 day<') == 2
