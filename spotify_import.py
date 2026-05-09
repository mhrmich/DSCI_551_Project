"""
spotify_import.py -- (OPTIONAL) Import real Spotify listening data into PostgreSQL
DSCI 551 | Music Analytics | Matthew Hrmich

OPTIONAL ENRICHMENT SCRIPT. The standalone synthetic pipeline
(generate_data.py + load_data.py) does not require this script -- it is
provided for users who want their own real Spotify listening history
loaded as a real user in the database alongside the synthetic ones.

Authenticates with Spotify, paginates through your recently played
tracks (real timestamps only -- no synthetic data), and inserts
everything into the music_analytics database.

Setup:
    1. Fill in SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET in .env
    2. In your Spotify Developer Dashboard app, add this redirect URI:
           http://127.0.0.1:8888/callback
    3. pip install -r requirements.txt
    4. python spotify_import.py

Running multiple times accumulates history -- each run only inserts
events newer than the most recent one already in the database.

Flags:
    --reset     Wipe all your listen events and re-import from scratch.
"""

import os
import random
import sys
from datetime import datetime, timedelta, timezone

import psycopg2
import spotipy
from dotenv import load_dotenv
from spotipy.oauth2 import SpotifyOAuth

# Load .env from the project root (the directory this script lives in).
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

SCOPES = "user-read-recently-played user-top-read user-read-private user-read-email"
REDIRECT_URI = "http://127.0.0.1:8888/callback"

DB_CONFIG = {
    "host":     os.getenv("PGHOST",     "localhost"),
    "port":     os.getenv("PGPORT",     "5432"),
    "user":     os.getenv("PGUSER",     "postgres"),
    "password": os.getenv("PGPASSWORD", ""),
    "dbname":   os.getenv("PGDATABASE", "music_analytics"),
}

PLAY_SOURCES = ["search", "playlist", "radio", "artist_page", "album_page", "home"]

MAX_PAGES = 10


def spotify_client():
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
        print("Make sure PostgreSQL is running and your .env credentials are correct.")
        raise SystemExit(1)


def fetch_recently_played(sp, after_ts=None):
    """Paginate through recently played; return all items up to MAX_PAGES * 50."""
    if after_ts:
        print(f"  Fetching recently played after {after_ts.strftime('%Y-%m-%d %H:%M:%S')} UTC...")
    else:
        print(f"  Fetching recently played (up to {MAX_PAGES} pages x 50 tracks)...")

    all_items = []

    kwargs = {"limit": 50}
    if after_ts is not None:
        after_ms = int((after_ts + timedelta(seconds=1)).replace(tzinfo=timezone.utc).timestamp() * 1000)
        kwargs["after"] = after_ms

    results    = sp.current_user_recently_played(**kwargs)
    page_items = results.get("items", [])
    all_items.extend(page_items)
    print(f"    Page 1: {len(page_items)} tracks")

    for page in range(2, MAX_PAGES + 1):
        cursors = results.get("cursors") or {}
        before  = cursors.get("before")
        if not before or not page_items:
            break

        results    = sp.current_user_recently_played(limit=50, before=int(before))
        page_items = results.get("items", [])
        if not page_items:
            break

        all_items.extend(page_items)
        print(f"    Page {page}: {len(page_items)} tracks")

    print(f"  Total recently played events fetched: {len(all_items)}")
    return all_items


def fetch_top_tracks(sp):
    """Top tracks across short/medium/long term, deduplicated."""
    print("  Fetching top tracks to enrich track catalog...")
    seen = set()
    all_tracks = []
    for term in ("short_term", "medium_term", "long_term"):
        results = sp.current_user_top_tracks(limit=50, time_range=term)
        for t in results.get("items", []):
            if t.get("id") and t["id"] not in seen:
                seen.add(t["id"])
                all_tracks.append(t)
    print(f"  Unique top tracks across all time ranges: {len(all_tracks)}")
    return all_tracks


def track_row(spotify_track):
    artist = spotify_track["artists"][0]["name"] if spotify_track.get("artists") else "Unknown"
    album  = spotify_track.get("album", {}).get("name", "")
    return {
        "spotify_id":  spotify_track["id"],
        "title":       spotify_track["name"][:200],
        "artist":      artist[:150],
        "album":       album[:200],
        "duration_ms": spotify_track["duration_ms"],
    }


def upsert_user(cur, display_name, email):
    cur.execute(
        """
        INSERT INTO users (username, email, created_at)
        VALUES (%s, %s, NOW())
        ON CONFLICT (email) DO UPDATE SET username = EXCLUDED.username
        RETURNING user_id
        """,
        (display_name[:100], email[:150]),
    )
    return cur.fetchone()[0]


def get_or_insert_track(cur, row):
    cur.execute(
        "SELECT track_id FROM tracks WHERE title = %s AND artist = %s LIMIT 1",
        (row["title"], row["artist"]),
    )
    existing = cur.fetchone()
    if existing:
        return existing[0]

    cur.execute(
        """
        INSERT INTO tracks (title, artist, album, duration_ms, genre)
        VALUES (%s, %s, %s, %s, 'spotify')
        RETURNING track_id
        """,
        (row["title"], row["artist"], row["album"], row["duration_ms"]),
    )
    return cur.fetchone()[0]


def get_latest_listen_ts(cur, user_id):
    cur.execute("SELECT MAX(played_at) FROM listens WHERE user_id = %s", (user_id,))
    return cur.fetchone()[0]


def main():
    reset_mode = "--reset" in sys.argv

    print("=== Spotify Authentication ===")
    print("A browser window will open. Log in and approve the permission request.")
    print(f"(Make sure '{REDIRECT_URI}' is listed in your Spotify app's Redirect URIs.)\n")

    sp = spotify_client()
    me = sp.current_user()

    display_name = me.get("display_name") or me["id"]
    email        = me.get("email") or f"{me['id']}@spotify.local"
    print(f"Logged in as: {display_name}  ({email})\n")

    print("=== Connecting to PostgreSQL ===")
    conn = db_conn()
    conn.autocommit = False
    cur  = conn.cursor()

    try:
        my_user_id = upsert_user(cur, display_name, email)
        conn.commit()
        print(f"  Your user_id: {my_user_id}")

        if reset_mode:
            print("\n  --reset: wiping all your listen events for a full re-import.")
            cur.execute("DELETE FROM listens WHERE user_id = %s", (my_user_id,))
            conn.commit()
            after_ts = None
        else:
            after_ts = get_latest_listen_ts(cur, my_user_id)
            if after_ts:
                print(f"\n  Incremental mode: importing events after {after_ts.strftime('%Y-%m-%d %H:%M:%S')} UTC")
            else:
                print("\n  No existing history -- importing everything available.")

        print("\n=== Fetching Spotify Data ===")
        recent_items = fetch_recently_played(sp, after_ts=after_ts)
        top_tracks   = fetch_top_tracks(sp)

        tracks_map = {}
        for item in recent_items:
            t = item.get("track")
            if t and t.get("id"):
                tracks_map[t["id"]] = track_row(t)
        for t in top_tracks:
            if t.get("id") and t["id"] not in tracks_map:
                tracks_map[t["id"]] = track_row(t)

        print(f"\n  Unique tracks across all sources: {len(tracks_map)}")

        print("\n=== Writing to PostgreSQL ===")
        spotify_id_to_db = {}
        for sid, row in tracks_map.items():
            spotify_id_to_db[sid] = get_or_insert_track(cur, row)
        print(f"  Processed {len(tracks_map)} tracks")

        cur.execute("SELECT played_at FROM listens WHERE user_id = %s", (my_user_id,))
        existing_timestamps = {row[0] for row in cur.fetchall()}

        listen_rows = []
        for item in recent_items:
            t = item.get("track")
            if not t or not t.get("id"):
                continue
            db_track_id = spotify_id_to_db.get(t["id"])
            if db_track_id is None:
                continue
            played_at = datetime.fromisoformat(
                item["played_at"].replace("Z", "+00:00")
            ).astimezone(timezone.utc).replace(tzinfo=None)
            if played_at in existing_timestamps:
                continue
            listen_rows.append((my_user_id, db_track_id, played_at, random.choice(PLAY_SOURCES)))

        if listen_rows:
            cur.executemany(
                "INSERT INTO listens (user_id, track_id, played_at, play_source) VALUES (%s, %s, %s, %s)",
                listen_rows,
            )
        conn.commit()

        cur.execute("SELECT COUNT(*) FROM listens WHERE user_id = %s", (my_user_id,))
        total = cur.fetchone()[0]

        print(f"\n  Inserted {len(listen_rows)} new listen events (real timestamps only)")
        print("\nDone!")
        print(f"  Your user_id        : {my_user_id}")
        print(f"  Total listen events : {total}")
        print("\nRun again later to accumulate more history as you listen.")
        print("Use --reset to wipe and re-import from scratch.")

    except Exception as e:
        conn.rollback()
        print(f"\nError, rolled back: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
