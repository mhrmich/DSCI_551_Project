"""
generate_data.py — Synthetic Dataset Generator
DSCI 551 | Music Analytics | Matthew Hrmich

Generates three CSV files in the data/ directory:
    users.csv    — 1,000 synthetic users
    tracks.csv   — 5,000 synthetic tracks (skipped if data/tracks.csv already exists)
    listens.csv  — 500,000 synthetic listen events

This script is fully standalone: it does NOT require Spotify API credentials.
If you have already populated tracks.csv from real Spotify data via
spotify_liked_tracks.py, this script will leave that file alone and generate
listen events that reference the existing track IDs.

The listen distribution is intentionally skewed:
  - A small group of "power users" (top 10%) account for 60% of all listens
    (realistic, and makes per-user index queries meaningful)
  - A subset of "popular tracks" (top 15%) receive 70% of all plays
    (gives the top-tracks aggregation query a realistic distribution)

Run from the project root:
    python generate_data.py
"""

import csv
import os
import random
from datetime import datetime, timedelta

from faker import Faker

# Configuration ---------------------------------------------------------------
NUM_USERS   = 1_000
NUM_TRACKS  = 5_000
NUM_LISTENS = 500_000

POWER_USER_SHARE    = 0.60   # top 10% of users get this share of all listens
POPULAR_TRACK_SHARE = 0.70   # top 15% of tracks get this share of all plays
HISTORY_DAYS        = 50

PLAY_SOURCES = ["search", "playlist", "radio", "artist_page", "album_page", "home"]

GENRES = [
    "pop", "rock", "indie", "hip-hop", "electronic", "r&b", "jazz",
    "folk", "country", "metal", "classical", "ambient", "house", "soul",
]

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
# -----------------------------------------------------------------------------


def build_weighted_ids(n, popular_share, popular_fraction=0.15):
    """Return a list of weights of length n where the top popular_fraction of
    IDs account for popular_share of total probability mass."""
    cutoff = max(1, int(n * popular_fraction))
    high_w = popular_share / cutoff
    low_w  = (1 - popular_share) / max(1, n - cutoff)
    return [high_w if i < cutoff else low_w for i in range(n)]


def random_timestamp(start, end):
    delta = end - start
    return start + timedelta(seconds=random.randint(0, int(delta.total_seconds())))


# Generators ------------------------------------------------------------------

def generate_users(fake, n):
    print(f"  Generating {n:,} users...")
    users = []
    start = datetime(2020, 1, 1)
    end   = datetime(2024, 6, 1)
    while len(users) < n:
        users.append({
            "username":   fake.user_name(),
            "email":      fake.unique.email(),
            "created_at": random_timestamp(start, end).strftime("%Y-%m-%d %H:%M:%S"),
        })
    return users


def generate_tracks(fake, n):
    print(f"  Generating {n:,} tracks...")
    tracks = []
    for _ in range(n):
        title_words = fake.words(nb=random.randint(1, 4))
        title  = " ".join(w.capitalize() for w in title_words)
        artist = fake.name()
        album  = " ".join(w.capitalize() for w in fake.words(nb=random.randint(1, 3)))
        duration_ms = random.randint(120_000, 300_000)
        tracks.append({
            "title":       title[:200],
            "artist":      artist[:150],
            "album":       album[:200],
            "duration_ms": duration_ms,
            "genre":       random.choice(GENRES),
        })
    return tracks


def generate_listens(n, num_users, num_tracks):
    print(f"  Generating {n:,} listen events (this may take ~30 seconds)...")
    user_weights  = build_weighted_ids(num_users,  POWER_USER_SHARE,    0.10)
    track_weights = build_weighted_ids(num_tracks, POPULAR_TRACK_SHARE, 0.15)

    user_ids  = random.choices(range(1, num_users  + 1), weights=user_weights,  k=n)
    track_ids = random.choices(range(1, num_tracks + 1), weights=track_weights, k=n)

    history_start = datetime.now() - timedelta(days=HISTORY_DAYS)
    history_end   = datetime.now()

    listens = []
    for uid, tid in zip(user_ids, track_ids):
        listens.append({
            "user_id":     uid,
            "track_id":    tid,
            "played_at":   random_timestamp(history_start, history_end).strftime("%Y-%m-%d %H:%M:%S"),
            "play_source": random.choice(PLAY_SOURCES),
        })
    return listens


# CSV writer ------------------------------------------------------------------

def write_csv(path, rows, fieldnames):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    size_mb = os.path.getsize(path) / 1_048_576
    print(f"  Wrote {len(rows):,} rows -> {path}  ({size_mb:.1f} MB)")


def count_csv_rows(path):
    with open(path, "r", encoding="utf-8") as f:
        return sum(1 for _ in f) - 1


# Main ------------------------------------------------------------------------

def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    fake = Faker()
    Faker.seed(42)
    random.seed(42)

    users_path   = os.path.join(DATA_DIR, "users.csv")
    tracks_path  = os.path.join(DATA_DIR, "tracks.csv")
    listens_path = os.path.join(DATA_DIR, "listens.csv")

    print("=== Generating synthetic dataset ===\n")

    users = generate_users(fake, NUM_USERS)
    write_csv(users_path, users, ["username", "email", "created_at"])

    if os.path.exists(tracks_path):
        existing_tracks = count_csv_rows(tracks_path)
        print(
            f"  data/tracks.csv already exists with {existing_tracks:,} rows -- "
            f"keeping it. (Delete the file and re-run to regenerate.)"
        )
        num_tracks = existing_tracks
    else:
        tracks = generate_tracks(fake, NUM_TRACKS)
        write_csv(tracks_path, tracks, ["title", "artist", "album", "duration_ms", "genre"])
        num_tracks = NUM_TRACKS

    listens = generate_listens(NUM_LISTENS, NUM_USERS, num_tracks)
    write_csv(listens_path, listens, ["user_id", "track_id", "played_at", "play_source"])

    print("\nDone! Next step: python load_data.py")


if __name__ == "__main__":
    main()
