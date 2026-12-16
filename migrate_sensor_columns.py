"""
Safe migration: add power_consumption, operating_hours, data_source, condition
columns to sensor_readings table if they don't already exist.

Run once:
    .\\venv\\Scripts\\python.exe migrate_sensor_columns.py
"""
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "instance", "assetguard.db")

NEW_COLUMNS = [
    ("power_consumption", "REAL"),
    ("operating_hours",   "REAL"),
    ("data_source",       "TEXT NOT NULL DEFAULT 'manual'"),
    ("condition",         "TEXT NOT NULL DEFAULT 'normal'"),
]


def migrate():
    if not os.path.exists(DB_PATH):
        print(f"Database not found at {DB_PATH} — skipping (will be created by app).")
        return

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(sensor_readings)")
    existing = {row[1] for row in cur.fetchall()}

    for col_name, col_def in NEW_COLUMNS:
        if col_name not in existing:
            sql = f"ALTER TABLE sensor_readings ADD COLUMN {col_name} {col_def}"
            cur.execute(sql)
            print(f"  Added column: {col_name}")
        else:
            print(f"  Column already exists: {col_name}")

    conn.commit()
    conn.close()
    print("Migration complete.")


if __name__ == "__main__":
    migrate()
