"""
generate_data.py — Synthetic Dataset Generator
DSCI 551 | Music Analytics | Matthew Hrmich

Generates two CSV files in the data/ directory:
  users.csv    — 1,000 synthetic users
  listens.csv  — 500,000 synthetic listen events

Tracks are NOT generated here. Run spotify_liked_tracks.py first to populate
the tracks table with your real Spotify library. The listen events generated
here reference those real track IDs (1 through NUM_TRACKS).

The listen distribution is intentionally skewed:
  - A small group of "power users" account for many listens
    (realistic, and makes per-user index queries more interesting)
  - A subset of tracks are "popular" and appear far more often
    (makes the top-tracks aggregation query meaningful)

Run from the project root:
    python generate_data.py
"""

import csv
import os
import random
from datetime import datetime, timedelta
from faker import Faker

# ── Configuration ──────────────────────────────────────────────────────────────
NUM_USERS   = 1000 # number of synthetic users to generate
NUM_TRACKS  = 5000 # roughly the number of like songs that I imported from Spotify
NUM_LISTENS = 500000 # number of synthetic listen events to generate

# "Power users" (top 10% of users) generate this share of all listens:
POWER_USER_SHARE = 0.60
# "Popular tracks" (top 15% of tracks) receive this share of all plays:
POPULAR_TRACK_SHARE = 0.70

# Listen events are spread over this many days of history
HISTORY_DAYS = 50

PLAY_SOURCES = ["search", "playlist", "radio", "artist_page", "album_page", "home"]

# location of the data directory relative to this script
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
# ───────────────────────────────────────────────────────────────────────────────


def build_weighted_ids(n: int, popular_share: float, popular_fraction: float = 0.15):
    """
    Returns a weight list so that the top (popular_fraction) of IDs
    account for popular_share of total probability mass.
    """
    cutoff = max(1, int(n * popular_fraction))  # number of power users (users with the highest share of listening events)
    high_w = popular_share / cutoff  # this is the weight for each power user (the proportion of listening events that each power user accounts for)
    low_w  = (1 - popular_share) / max(1, n - cutoff)  # this is the weight for each non-power user
    return [high_w if i < cutoff else low_w for i in range(n)]  


def random_timestamp(start: datetime, end: datetime) -> datetime:
    delta = end - start
    return start + timedelta(seconds=random.randint(0, int(delta.total_seconds())))


def generate_users(fake: Faker, n: int) -> list[dict]:
    '''
    Uses Faker to generate synthetic user data. Each user has a username, email
    '''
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


def generate_listens(n: int, num_users: int, num_tracks: int) -> list[dict]:
    '''
    Generates synthetic listen events based on weighted distributions for users and tracks.
    '''
    print(f"  Generating {n:,} listen events (this may take ~30 seconds)...")

    # Create weighted distributions for users and tracks using the build_weighted_ids function
    user_weights  = build_weighted_ids(num_users,  POWER_USER_SHARE,    0.10)
    track_weights = build_weighted_ids(num_tracks, POPULAR_TRACK_SHARE, 0.15)

    # Randomly sample user IDs and track IDs according to the weighted distributions
    user_ids  = random.choices(range(1, num_users  + 1), weights=user_weights,  k=n)
    track_ids = random.choices(range(1, num_tracks + 1), weights=track_weights, k=n)

    # Create the start and end of the time range that the listening events will be distributed across.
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


def write_csv(path: str, rows: list[dict], fieldnames: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    size_mb = os.path.getsize(path) / 1_048_576
    print(f"  Wrote {len(rows):,} rows → {path}  ({size_mb:.1f} MB)")


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    fake = Faker()
    Faker.seed(42)
    random.seed(42)

    print("=== Generating synthetic dataset ===")
    print("(Tracks are sourced from your Spotify liked songs — not generated here)\n")

    users = generate_users(fake, NUM_USERS)
    write_csv(
        os.path.join(DATA_DIR, "users.csv"),
        users,
        ["username", "email", "created_at"],
    )

    listens = generate_listens(NUM_LISTENS, NUM_USERS, NUM_TRACKS)
    write_csv(
        os.path.join(DATA_DIR, "listens.csv"),
        listens,
        ["user_id", "track_id", "played_at", "play_source"],
    )

    print("\nDone! Next step: python load_data.py")


if __name__ == "__main__":
    main()
