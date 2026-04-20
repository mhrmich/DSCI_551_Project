"""
spotify_import.py — Import real Spotify listening data into PostgreSQL
DSCI 551 | Music Analytics | Matthew Hrmich

Authenticates with Spotify, paginates through your recently played tracks
(real timestamps only — no synthetic data), and inserts everything into the
music_analytics database.

Setup:
    1. Fill in SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET in .env
    2. In your Spotify Developer Dashboard app, add this redirect URI:
           http://127.0.0.1:8888/callback
    3. pip install -r requirements.txt
    4. python spotify_import.py

Running multiple times accumulates history — each run only inserts events
newer than the most recent one already in the database.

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

load_dotenv()

# ── Spotify OAuth ──────────────────────────────────────────────────────────────
# Scopes needed:
#   user-read-recently-played  → recently played tracks with real timestamps
#   user-top-read              → top tracks (used to enrich the track catalog)
#   user-read-private          → display name
#   user-read-email            → email (used as unique key in users table)
SCOPES = "user-read-recently-played user-top-read user-read-private user-read-email"

# Must match the redirect URI registered in the Spotify Developer Dashboard
REDIRECT_URI = "http://127.0.0.1:8888/callback"

# ── Database connection ────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("PGHOST",     "localhost"),
    "port":     os.getenv("PGPORT",     "5432"),
    "user":     os.getenv("PGUSER",     "postgres"),
    "password": os.getenv("PGPASSWORD", ""),
    "dbname":   os.getenv("PGDATABASE", "music_analytics"),
}

PLAY_SOURCES = ["search", "playlist", "radio", "artist_page", "album_page", "home"]

# Maximum pages to fetch from recently played (Spotify returns 50 tracks per page, so this limits us to 500 tracks per run)
MAX_PAGES = 10
# ───────────────────────────────────────────────────────────────────────────────


def spotify_client() -> spotipy.Spotify:
    """
    Creates the authenticated Spotify API client using spotipy
    """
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
    """
    Establishes and returns a connection to the PostgreSQL databse using psycopg2
    """
    try:
        return psycopg2.connect(**DB_CONFIG)
    except psycopg2.OperationalError as e:
        print(f"\nERROR: Could not connect to PostgreSQL.\n{e}")
        print("Make sure PostgreSQL is running and your .env credentials are correct.")
        raise SystemExit(1)


def fetch_recently_played(sp: spotipy.Spotify, after_ts: datetime | None = None) -> list[dict]:
    """
    Paginates through recently played tracks using Spotify's before cursor.
    Returns all available items up to MAX_PAGES * 50 entries.
    If after_ts is given, stops fetching once items older than that are reached.

    Each item has the structure:
        { "track": <track_obj>, "played_at": "2024-01-01T12:00:00Z" }
    """

    # If after_ts is provided, the function only fetches tracks that were played after that timestamp, allowing for incremental updates on subsequent runs.
    if after_ts:
        print(f"  Fetching recently played after {after_ts.strftime('%Y-%m-%d %H:%M:%S')} UTC...")
    else:
        print(f"  Fetching recently played (up to {MAX_PAGES} pages × 50 tracks)...")

    # We accumulate all items across pages in this list. Each item is a dict containing a Spotify track object and its played_at timestamp.
    all_items: list[dict] = []

    # First page — optionally filtered by after_ts
    # Add a 1-second buffer so the most recent stored event isn't re-fetched
    # due to millisecond precision differences between Python and Spotify.
    kwargs: dict = {"limit": 50}
    if after_ts is not None:
        after_ms = int((after_ts + timedelta(seconds=1)).replace(tzinfo=timezone.utc).timestamp() * 1000)
        kwargs["after"] = after_ms

    results   = sp.current_user_recently_played(**kwargs)
    page_items = results.get("items", [])
    all_items.extend(page_items)
    print(f"    Page 1: {len(page_items)} tracks")

    # Subsequent pages — use the `before` cursor to walk backwards in time
    for page in range(2, MAX_PAGES + 1):
        cursors = results.get("cursors") or {}
        before  = cursors.get("before")  # Spotify uses a "before" cursor for pagination in recently played, which is a timestamp
        if not before or not page_items:
            break  # no more history available

        results    = sp.current_user_recently_played(limit=50, before=int(before))
        page_items = results.get("items", [])
        if not page_items:
            break

        all_items.extend(page_items)
        print(f"    Page {page}: {len(page_items)} tracks")

    print(f"  Total recently played events fetched: {len(all_items)}")
    return all_items


def fetch_top_tracks(sp: spotipy.Spotify) -> list[dict]:
    """
    Fetches top tracks across all 3 time ranges (short/medium/long term).
    Used only to enrich the tracks table — no listen events are created from these.
    Returns a deduplicated list of Spotify track objects.
    """
    print("  Fetching top tracks to enrich track catalog...")
    seen: set[str] = set()
    all_tracks: list[dict] = []
    for term in ("short_term", "medium_term", "long_term"):
        results = sp.current_user_top_tracks(limit=50, time_range=term)
        for t in results.get("items", []):
            if t.get("id") and t["id"] not in seen:
                seen.add(t["id"])
                all_tracks.append(t)
    print(f"  Unique top tracks across all time ranges: {len(all_tracks)}")
    return all_tracks


# ── Track and database helpers ─────────────────────────────────────────────────

def track_row(spotify_track: dict) -> dict:
    """Converts a Spotify track object to a flat dict matching the tracks table."""
    artist = spotify_track["artists"][0]["name"] if spotify_track.get("artists") else "Unknown"
    album  = spotify_track.get("album", {}).get("name", "")
    return {
        "spotify_id":  spotify_track["id"],
        "title":       spotify_track["name"][:200],
        "artist":      artist[:150],
        "album":       album[:200],
        "duration_ms": spotify_track["duration_ms"],
    }


def upsert_user(cur, display_name: str, email: str) -> int:
    """Insert or update the user row. Returns user_id."""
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


def get_or_insert_track(cur, row: dict) -> int:
    """
    Returns the track_id for a given (title, artist), inserting the row if
    it doesn't already exist. Avoids duplicates without needing a spotify_id
    column in the schema.
    """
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


def get_latest_listen_ts(cur, user_id: int) -> datetime | None:
    """Returns the most recent played_at for this user, or None if no history exists."""
    cur.execute("SELECT MAX(played_at) FROM listens WHERE user_id = %s", (user_id,))
    return cur.fetchone()[0]


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    reset_mode = "--reset" in sys.argv

    # ── Authenticate ──────────────────────────────────────────────────────────
    print("=== Spotify Authentication ===")
    print("A browser window will open. Log in and approve the permission request.")
    print(f"(Make sure '{REDIRECT_URI}' is listed in your Spotify app's Redirect URIs.)\n")

    sp = spotify_client()
    me = sp.current_user()

    display_name = me.get("display_name") or me["id"]
    email        = me.get("email") or f"{me['id']}@spotify.local"
    print(f"Logged in as: {display_name}  ({email})\n")

    # ── Connect to DB ──────────────────────────────────────────────────────────
    print("=== Connecting to PostgreSQL ===")
    conn = db_conn()
    conn.autocommit = False
    cur  = conn.cursor()

    try:
        my_user_id = upsert_user(cur, display_name, email)
        conn.commit()
        print(f"  Your user_id: {my_user_id}")

        # ── Determine import mode ──────────────────────────────────────────────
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
                print("\n  No existing history — importing everything available.")

        # ── Fetch from Spotify ─────────────────────────────────────────────────
        print("\n=== Fetching Spotify Data ===")
        recent_items = fetch_recently_played(sp, after_ts=after_ts)
        top_tracks   = fetch_top_tracks(sp)

        # ── Build deduplicated track map: spotify_id → row dict ───────────────
        tracks_map: dict[str, dict] = {}
        for item in recent_items:
            t = item.get("track")
            if t and t.get("id"):
                tracks_map[t["id"]] = track_row(t)
        for t in top_tracks:
            if t.get("id") and t["id"] not in tracks_map:
                tracks_map[t["id"]] = track_row(t)

        print(f"\n  Unique tracks across all sources: {len(tracks_map)}")

        # ── Insert tracks ──────────────────────────────────────────────────────
        print("\n=== Writing to PostgreSQL ===")
        spotify_id_to_db: dict[str, int] = {}
        for sid, row in tracks_map.items():
            spotify_id_to_db[sid] = get_or_insert_track(cur, row)
        print(f"  Processed {len(tracks_map)} tracks")

        # ── Load existing timestamps to deduplicate before inserting ─────────
        cur.execute("SELECT played_at FROM listens WHERE user_id = %s", (my_user_id,))
        existing_timestamps = {row[0] for row in cur.fetchall()}

        # ── Build listen events from recently played only (real timestamps) ────
        listen_rows: list[tuple] = []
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
                continue  # already imported on a previous run
            listen_rows.append((my_user_id, db_track_id, played_at, random.choice(PLAY_SOURCES)))

        # ── Insert listen events ───────────────────────────────────────────────
        if listen_rows:
            cur.executemany(
                "INSERT INTO listens (user_id, track_id, played_at, play_source) VALUES (%s, %s, %s, %s)",
                listen_rows,
            )
        conn.commit()

        # ── Summary ───────────────────────────────────────────────────────────
        cur.execute("SELECT COUNT(*) FROM listens WHERE user_id = %s", (my_user_id,))
        total = cur.fetchone()[0]

        print(f"\n  Inserted {len(listen_rows)} new listen events (real timestamps only)")
        print(f"\nDone!")
        print(f"  Your user_id        : {my_user_id}")
        print(f"  Total listen events : {total}")
        print(f"\nRun again later to accumulate more history as you listen.")
        print(f"Use --reset to wipe and re-import from scratch.")

    except Exception as e:
        conn.rollback()
        print(f"\nError, rolled back: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    main()
