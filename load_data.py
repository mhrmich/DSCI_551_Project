"""
load_data.py — Load generated CSVs into PostgreSQL
DSCI 551 | Music Analytics | Matthew Hrmich

Bulk-loads the three CSVs produced by generate_data.py into the
music_analytics database, in foreign-key order:
    users.csv   ->  users
    tracks.csv  ->  tracks    (only loaded if the table is empty)
    listens.csv ->  listens

Uses PostgreSQL's COPY command (via psycopg2) for fast bulk loading.

Prerequisites:
    1. Database created:    psql -U postgres -c "CREATE DATABASE music_analytics;"
    2. Schema applied:      psql -U postgres -d music_analytics -f schema.sql
    3. Data generated:      python generate_data.py
    4. .env file present with PG* connection variables (see .env.example)

Run from the project root:
    python load_data.py
"""

import os
import time

import psycopg2
from dotenv import load_dotenv

# Load .env from the project root (the directory this script lives in).
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

DB_CONFIG = {
    "host":     os.getenv("PGHOST",     "localhost"),
    "port":     os.getenv("PGPORT",     "5432"),
    "user":     os.getenv("PGUSER",     "postgres"),
    "password": os.getenv("PGPASSWORD", ""),
    "dbname":   os.getenv("PGDATABASE", "music_analytics"),
}

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def get_conn():
    try:
        return psycopg2.connect(**DB_CONFIG)
    except psycopg2.OperationalError as e:
        print(f"\nERROR: Could not connect to PostgreSQL.\n{e}")
        print("\nMake sure PostgreSQL is running and your .env credentials are correct.")
        print("Required env vars: PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE")
        raise SystemExit(1)


def copy_csv(cur, table, csv_path, columns):
    abs_path = os.path.abspath(csv_path)
    if not os.path.exists(abs_path):
        print(f"  ERROR: {abs_path} not found. Run generate_data.py first.")
        raise SystemExit(1)

    col_list = ", ".join(columns)
    sql = f"COPY {table} ({col_list}) FROM STDIN WITH CSV HEADER"

    t0 = time.time()
    with open(abs_path, "r", encoding="utf-8") as f:
        cur.copy_expert(sql, f)
    elapsed = time.time() - t0

    cur.execute(f"SELECT COUNT(*) FROM {table}")
    count = cur.fetchone()[0]
    print(f"  Loaded {count:,} rows into {table}  ({elapsed:.1f}s)")


def table_row_count(cur, table):
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    return cur.fetchone()[0]


def main():
    print("=== Loading data into PostgreSQL ===")
    print(f"  host={DB_CONFIG['host']}  db={DB_CONFIG['dbname']}  user={DB_CONFIG['user']}\n")

    conn = get_conn()
    conn.autocommit = False
    cur = conn.cursor()

    try:
        # users -- always load
        copy_csv(
            cur, "users",
            os.path.join(DATA_DIR, "users.csv"),
            ["username", "email", "created_at"],
        )

        # tracks -- only load if the table is empty
        if table_row_count(cur, "tracks") == 0:
            copy_csv(
                cur, "tracks",
                os.path.join(DATA_DIR, "tracks.csv"),
                ["title", "artist", "album", "duration_ms", "genre"],
            )
        else:
            existing = table_row_count(cur, "tracks")
            print(
                f"  tracks table already has {existing:,} rows -- "
                f"skipping. (TRUNCATE the table to force a reload.)"
            )

        # listens -- always load
        copy_csv(
            cur, "listens",
            os.path.join(DATA_DIR, "listens.csv"),
            ["user_id", "track_id", "played_at", "play_source"],
        )

        # Refresh planner statistics
        print("  Running ANALYZE to refresh planner statistics...")
        cur.execute("ANALYZE users; ANALYZE tracks; ANALYZE listens;")

        conn.commit()
        print("\nAll data loaded successfully.")
        print("Next step: python app/app.py  (then open http://localhost:5000)")

    except Exception as e:
        conn.rollback()
        print(f"\nError during load, rolled back: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
