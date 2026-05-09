"""
setup_database.py — One-shot project setup
DSCI 551 | Music Analytics | Matthew Hrmich

Runs the full reproduction pipeline end-to-end:
    1. Create the database (if it doesn't exist)
    2. Apply schema.sql (drops existing tables, re-creates them)
    3. Generate synthetic data (users.csv, tracks.csv, listens.csv)
    4. Bulk-load all CSVs into PostgreSQL
    5. Run ANALYZE so the planner has fresh statistics

Prerequisites:
    - PostgreSQL running locally
    - Python dependencies installed: pip install -r requirements.txt
    - .env present (copy from .env.example) with PG* credentials

Run from the project root:
    python setup_database.py
"""

import os
import subprocess
import sys

import psycopg2
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(ROOT, ".env"))

PG_HOST     = os.getenv("PGHOST",     "localhost")
PG_PORT     = os.getenv("PGPORT",     "5432")
PG_USER     = os.getenv("PGUSER",     "postgres")
PG_PASSWORD = os.getenv("PGPASSWORD", "")
PG_DATABASE = os.getenv("PGDATABASE", "music_analytics")


def step(msg: str) -> None:
    print(f"\n=== {msg} ===")


def run_python(script: str) -> None:
    """Run another script in this project using the same Python interpreter."""
    result = subprocess.run([sys.executable, os.path.join(ROOT, script)])
    if result.returncode != 0:
        print(f"\nERROR: {script} failed (exit code {result.returncode}).")
        sys.exit(result.returncode)


def ensure_database_exists() -> None:
    """
    Connect to the default 'postgres' maintenance DB and create the
    target database if it doesn't already exist.
    """
    step(f"Ensuring database '{PG_DATABASE}' exists")
    try:
        conn = psycopg2.connect(
            host=PG_HOST, port=PG_PORT, user=PG_USER,
            password=PG_PASSWORD, dbname="postgres",
        )
    except psycopg2.OperationalError as e:
        print(f"\nERROR: Could not connect to PostgreSQL.\n{e}")
        print("\nMake sure PostgreSQL is running and your .env credentials are correct.")
        sys.exit(1)

    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (PG_DATABASE,))
    if cur.fetchone():
        print(f"  Database '{PG_DATABASE}' already exists.")
    else:
        cur.execute(f'CREATE DATABASE "{PG_DATABASE}"')
        print(f"  Created database '{PG_DATABASE}'.")
    cur.close()
    conn.close()


def apply_schema() -> None:
    """Connect to the target DB and execute schema.sql."""
    step("Applying schema.sql")
    schema_path = os.path.join(ROOT, "schema.sql")
    if not os.path.exists(schema_path):
        print(f"  ERROR: {schema_path} not found.")
        sys.exit(1)

    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    conn = psycopg2.connect(
        host=PG_HOST, port=PG_PORT, user=PG_USER,
        password=PG_PASSWORD, dbname=PG_DATABASE,
    )
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(schema_sql)
    cur.close()
    conn.close()
    print("  Schema applied.")


def main():
    print("DSCI 551 — Music Analytics: One-shot setup\n")
    print(f"  host={PG_HOST}  db={PG_DATABASE}  user={PG_USER}")

    ensure_database_exists()
    apply_schema()

    step("Generating synthetic data")
    run_python("generate_data.py")

    step("Loading data into PostgreSQL")
    run_python("load_data.py")

    print("\n" + "=" * 60)
    print("Setup complete. Start the Flask app with:")
    print("    python app/app.py")
    print("Then open http://localhost:5000 in your browser.")
    print("=" * 60)


if __name__ == "__main__":
    main()
