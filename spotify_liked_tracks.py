"""
spotify_liked_tracks.py — Import all liked/saved Spotify tracks into PostgreSQL
DSCI 551 | Music Analytics | Matthew Hrmich

Fetches every track from your Spotify Liked Songs library (up to 5000+)
and inserts them into the tracks table. Run this BEFORE generate_data.py
so that synthetic listen events reference real song names.

Usage:
    python spotify_liked_tracks.py           # import all liked songs
    python spotify_liked_tracks.py --reset   # clear tracks table first, then import
"""

import os
import sys
import time

import psycopg2
import spotipy
from dotenv import load_dotenv
from spotipy.oauth2 import SpotifyOAuth

load_dotenv()

# ── Spotify OAuth ──────────────────────────────────────────────────────────────
SCOPES       = "user-library-read"
REDIRECT_URI = "http://127.0.0.1:8888/callback"

# ── Database connection ────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("PGHOST",     "localhost"),
    "port":     os.getenv("PGPORT",     "5432"),
    "user":     os.getenv("PGUSER",     "postgres"),
    "password": os.getenv("PGPASSWORD", ""),
    "dbname":   os.getenv("PGDATABASE", "music_analytics"),
}

BATCH_SIZE = 50   # Spotify's max per request
# ───────────────────────────────────────────────────────────────────────────────


def spotify_client() -> spotipy.Spotify:
    auth = SpotifyOAuth(
        client_id=os.getenv("SPOTIFY_CLIENT_ID"),
        client_secret=os.getenv("SPOTIFY_CLIENT_SECRET"),
        redirect_uri=REDIRECT_URI,
        scope=SCOPES,
        open_browser=True,
        cache_path=".spotify_token_cache",
    )
    return spotipy.Spotify(auth_manager=auth)


def db_conn():
    try:
        return psycopg2.connect(**DB_CONFIG)
    except psycopg2.OperationalError as e:
        print(f"\nERROR: Could not connect to PostgreSQL.\n{e}")
        raise SystemExit(1)


def fetch_all_liked_tracks(sp: spotipy.Spotify) -> list[dict]:
    """
    Paginates through the entire Liked Songs library using offset-based
    pagination. Returns a list of Spotify track objects.
    """
    all_tracks: list[dict] = []
    offset = 0

    # First call to get total count
    result = sp.current_user_saved_tracks(limit=BATCH_SIZE, offset=0)
    total  = result["total"]
    print(f"  Your library has {total:,} liked songs. Fetching...")

    while True:
        items = result.get("items", [])
        if not items:
            break

        for item in items:
            t = item.get("track")
            if t and t.get("id"):
                all_tracks.append(t)

        offset += len(items)
        print(f"  Fetched {offset:,} / {total:,}", end="\r")

        if offset >= total:
            break

        time.sleep(0.05)  # stay well within Spotify rate limits
        result = sp.current_user_saved_tracks(limit=BATCH_SIZE, offset=offset)

    print(f"\n  Done — {len(all_tracks):,} tracks retrieved")
    return all_tracks


def track_row(t: dict) -> tuple:
    """Convert a Spotify track object to a DB insert tuple."""
    artist = t["artists"][0]["name"] if t.get("artists") else "Unknown"
    album  = t.get("album", {}).get("name", "") or ""
    title  = t.get("name", "Unknown") or "Unknown"
    return (
        title[:200],
        artist[:150],
        album[:200],
        t.get("duration_ms", 210_000),
        "spotify",
    )


def main():
    reset_mode = "--reset" in sys.argv

    print("=== Spotify Authentication ===")
    sp = spotify_client()
    print(f"  Authenticated.\n")

    print("=== Fetching Liked Songs ===")
    tracks = fetch_all_liked_tracks(sp)

    print("\n=== Writing to PostgreSQL ===")
    conn = db_conn()
    conn.autocommit = False
    cur  = conn.cursor()

    try:
        if reset_mode:
            print("  --reset: clearing tracks table (this also clears listens via CASCADE).")
            cur.execute("TRUNCATE tracks RESTART IDENTITY CASCADE;")
            conn.commit()

        # Check how many tracks are already in the table
        cur.execute("SELECT COUNT(*) FROM tracks;")
        existing_count = cur.fetchone()[0]
        if existing_count > 0 and not reset_mode:
            print(f"  {existing_count:,} tracks already in DB. Skipping duplicates by title+artist.")

        inserted = 0
        skipped  = 0
        for t in tracks:
            row = track_row(t)
            cur.execute(
                "SELECT 1 FROM tracks WHERE title = %s AND artist = %s LIMIT 1",
                (row[0], row[1]),
            )
            if cur.fetchone():
                skipped += 1
                continue
            cur.execute(
                """
                INSERT INTO tracks (title, artist, album, duration_ms, genre)
                VALUES (%s, %s, %s, %s, %s)
                """,
                row,
            )
            inserted += 1

        conn.commit()

        cur.execute("SELECT COUNT(*) FROM tracks;")
        total = cur.fetchone()[0]

        print(f"  Inserted : {inserted:,} new tracks")
        print(f"  Skipped  : {skipped:,} already existed")
        print(f"  Total    : {total:,} tracks in DB")
        print(f"\nDone! Run generate_data.py next to generate synthetic users and listens.")

    except Exception as e:
        conn.rollback()
        print(f"\nError, rolled back: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
