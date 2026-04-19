"""
load_data.py — Load generated CSVs into PostgreSQL
DSCI 551 | Music Analytics | Matthew Hrmich

Uses PostgreSQL's COPY command (via psycopg2) for fast bulk loading.
Expects the schema to already be applied:
    psql -U postgres -d music_analytics -f sql/schema.sql

Run from the project root:
    python scripts/load_data.py
"""

import os
import time
import psycopg2

# ── Database connection ────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("PGHOST",     "localhost"),
    "port":     os.getenv("PGPORT",     "5432"),
    "user":     os.getenv("PGUSER",     "postgres"),
    "password": os.getenv("PGPASSWORD", ""),
    "dbname":   os.getenv("PGDATABASE", "music_analytics"),
}

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
# ───────────────────────────────────────────────────────────────────────────────


def get_conn():
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        return conn
    except psycopg2.OperationalError as e:
        print(f"\nERROR: Could not connect to PostgreSQL.\n{e}")
        print("\nMake sure PostgreSQL is running and your credentials are correct.")
        print("You can set env vars: PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE")
        raise SystemExit(1)


def copy_csv(cur, table: str, csv_path: str, columns: list[str]) -> None:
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


def main():
    print("=== Loading data into PostgreSQL ===")
    conn = get_conn()
    conn.autocommit = False
    cur = conn.cursor()

    try:
        # Tracks are already loaded via spotify_liked_tracks.py — skip here.
        # Load in FK order: users → listens
        copy_csv(cur, "users",   os.path.join(DATA_DIR, "users.csv"),
                 ["username", "email", "created_at"])

        copy_csv(cur, "listens", os.path.join(DATA_DIR, "listens.csv"),
                 ["user_id", "track_id", "played_at", "play_source"])

        conn.commit()
        print("\nAll data loaded successfully.")
        print("Next step: python app/app.py")

    except Exception as e:
        conn.rollback()
        print(f"\nError during load, rolled back: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
