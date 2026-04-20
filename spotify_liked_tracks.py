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
SCOPES       = "user-library-read"  # scope needed to read user's liked/saved tracks
REDIRECT_URI = "http://127.0.0.1:8888/callback" # Spotify requires a redirect URI

# ── Database connection ────────────────────────────────────────────────────────
DB_CONFIG = {
    "host":     os.getenv("PGHOST",     "localhost"),
    "port":     os.getenv("PGPORT",     "5432"),
    "user":     os.getenv("PGUSER",     "postgres"),
    "password": os.getenv("PGPASSWORD", ""),
    "dbname":   os.getenv("PGDATABASE", "music_analytics"),
}

BATCH_SIZE = 50   # Spotify won't return more than 50 tracks per API call, so we have to paginate through results
# ───────────────────────────────────────────────────────────────────────────────


def spotify_client() -> spotipy.Spotify:
    '''
    Authenticates with Spotify using spotipy and returns a Spotify client instance.
    Uses the SpotifyOAuth flow, which will open a browser window for the user to log in and authorize the app. The access token is cached in .spotify_token_cache for future runs.
    We use spotipy to simplify the process of making API calls to Spotify
    '''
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
    '''
    Establishes and returns a connection to the PostgreSQL database using psycopg2.
    This is used in main() to create a cursor to execute SQL commands.
    '''
    try:
        return psycopg2.connect(**DB_CONFIG)  # Unpack the DB_CONFIG dictionary into keyword arguments
    except psycopg2.OperationalError as e:
        print(f"\nERROR: Could not connect to PostgreSQL.\n{e}")
        raise SystemExit(1)


def fetch_all_liked_tracks(sp: spotipy.Spotify) -> list[dict]:
    """
    Paginates through the entire Liked Songs library using offset-based
    pagination. Returns a list of Spotify track objects.
    """
    all_tracks: list[dict] = []  # each item will be a Spotify track object (dict) as returned by the API  
    offset = 0

    # First call to get total count
    result = sp.current_user_saved_tracks(limit=BATCH_SIZE, offset=0)
    total  = result["total"]
    print(f"  Your library has {total:,} liked songs. Fetching...")

    # Loop through pages of results until all liked songs have been fetched
    while True:
        items = result.get("items", [])

        # Break the loop if there are no more liked songs to fetch (or if the library is empty)
        if not items:
            break

        # Each item in the "items" list is a dict with a "track" key that contains the 
        for item in items:
            t = item.get("track")
            if t and t.get("id"):  # only consider tracks with a valid Spotify ID (skips local files or unavailable tracks)
                all_tracks.append(t)

        # update the offset for the next page of results and print progress
        offset += len(items)
        print(f"  Fetched {offset:,} / {total:,}", end="\r")

        # Break the loop if all tracks have been fetched
        if offset >= total:
            break

        time.sleep(0.05)  # Small delay to avoid hitting Spotify rate limits
        result = sp.current_user_saved_tracks(limit=BATCH_SIZE, offset=offset)

    print(f"\n  Done — {len(all_tracks):,} tracks retrieved")
    return all_tracks


def track_row(t: dict) -> tuple:
    """
    Convert a Spotify track object to a DB insert tuple.
    """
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
    reset_mode = "--reset" in sys.argv # if --reset flag is provided, we will clear the tracks table before importing new tracks

    # Authenticate with Spotify and create a client instance using our spotify_client() function to make API calls 
    print("=== Spotify Authentication ===")
    sp = spotify_client()
    print(f"  Authenticated.\n")

    # Fetch all liked songs from the user's Spotify library using our fetch_all_liked_tracks() function
    print("=== Fetching Liked Songs ===")
    tracks = fetch_all_liked_tracks(sp)

    # Create a connection to the PostgreSQL database using our db_conn() function and insert fetched tracks into the tracks table. We check for duplicates by title+artist to avoid inserting the same track multiple times if the script is run more than once without --reset.
    print("\n=== Writing to PostgreSQL ===")
    conn = db_conn()
    conn.autocommit = False
    cur  = conn.cursor()

    try:

        # If reset_mode is enabled, we truncate the tracks table, which also cascades to clear the listens table due to the foreign key constraint. This allows us to start fresh if we want to re-import tracks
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

            # Check if a track with the same title and artist already exists in the database to avoid duplicates
            cur.execute(
                "SELECT 1 FROM tracks WHERE title = %s AND artist = %s LIMIT 1",
                (row[0], row[1]),
            )
            if cur.fetchone():
                skipped += 1
                continue

            # Insert the track into the database
            cur.execute(
                """
                INSERT INTO tracks (title, artist, album, duration_ms, genre)
                VALUES (%s, %s, %s, %s, %s)
                """,
                row,
            )
            inserted += 1

        conn.commit() # commit all inserts at once after the loop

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
