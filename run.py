"""Start the habit tracker on this computer."""

from habit_tracker.web import create_app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)
