# Habit Tracker

I built this habit tracker for the course- Object Oriented and Functional Programming with Python portfolio. It uses **Flask** and **SQLite** to track daily and weekly habits. You can check them off on a calendar and see your longest streaks in Analytics.

## Setup

Use Python 3.12. I tested the app on Windows only with Python 3.12.10. SQLite comes with Python.

Open a terminal in the folder with  run.py  and  requirements.txt .

### Windows PowerShell

    python --version
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe run.py


### macOS or Linux

    python3.12 --version
    python3.12 -m venv .venv
    ./.venv/bin/python -m pip install -r requirements.txt
    ./.venv/bin/python run.py


Leave the terminal open and go to  http://127.0.0.1:5000  in your browser. Press Ctrl+C in the terminal to quitt  the app.

## How to use

- Click **Add habit**, give it a name, and choose **Daily** or **Weekly**. The description is not necessary.
- Use **Edit** to change the name or description. The schedule stays fixed. To remove a habit and its check-offs, click **Delete** and confirm.
- Switch between **Week** and **Month**. Use the arrows to move through the calendar or click **Today** to jump back.
- Click an empty box for the day you did the habit. You can log today or up to seven days back, starting on the day you created the habit. Future dates are disabled.
- Daily habits allow one check-off per day. Weekly habits allow one per Monday-Sunday week. After a weekly check-off, the other boxes in that week are locked.
- Click a green tick to undo it within seven days of the date you marked. Older check-offs stay visible as history.

## Demo data (November 2026)

On the first run, the app creates instance/habits.db and adds five habits with four weeks of sample check-offs. If you delete a sample habit, it stays deleted after restart.

With the app running, go to  http://127.0.0.1:5000/?view=month&date=2026-11-01  to see the November calendar. These are the longest streaks in the demo.

- Exercise (Daily) 16 days
- Drink 3+ Liters of Water (Daily) 6 days
- Reading (Daily) 22 days
- Journaling (Daily)4 days
- Laundry (Weekly) 4 weeks

Open **Analytics** at http://127.0.0.1:5000/analytics **All**, **Daily**, and **Weekly** filter the habit list. The overall longest streak compares all habits and shows ties. A day counts as one period for a daily habit, and a week counts as one period for a weekly habit. Reading leads in the demo with 22 days in a row.

## Run the tests

Once the dependencies are installed, run the tests from the project folder. Use  -v  instead of  -q  to see each test name.

**Windows**

    .\.venv\Scripts\python.exe -m pytest -q


**macOS or Linux**

    ./.venv/bin/python -m pytest -q


The tests cover dates, saving and reloading data, demo setup, streaks and ties, habit actions, and Flask routes. Database tests use temporary files.

## Project layout

    habit-tracker/
      run.py                  # Starts Flask
      requirements.txt        # Pinned Python dependencies
      habit_tracker/
        models.py           # Habits, check-offs, streaks, and date rules
        storage.py          # SQLite and the one-time demo setup
        manager.py          # Rules for habit actions
        analytics.py        # Pure functions for filtering and streaks
        web.py              # Flask app and routes
        templates/          # Jinja HTML templates
        static/             # CSS and dialog JavaScript
      tests/                  # Unit and Flask route tests


## Dates saved for each check-off

-  completion_date  is the calendar day you selected.
-  logged_at  is when you saved the entry. If you log yesterday's habit today, this still records today's entry time.
-  period_start  is the selected day for daily habits and the Monday of that week for weekly habits.
