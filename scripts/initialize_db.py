"""Create the SQLite tables and demo users.  Usage:
    python scripts/initialize_db.py            # tables + users
    python scripts/initialize_db.py --seed     # also add analysed demo transactions
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.app import create_app  # noqa: E402
from backend.database import seed_demo_transactions  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", action="store_true", help="add demo transactions/alerts if the DB is empty")
    args = ap.parse_args()
    app = create_app()          # creating the app initialises the database
    print("Database ready at", app.config["DATABASE_PATH"])
    if args.seed:
        print("Seeded", seed_demo_transactions(app), "demo transactions")


if __name__ == "__main__":
    main()
