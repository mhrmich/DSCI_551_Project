# Music Listening Analytics -- DSCI 551 Project

**Author:** Matthew Hrmich
**Course:** DSCI 551 -- Foundations of Data Management
**Topic:** PostgreSQL -- B-tree Indexing & Query Planner

A small Flask web application backed by a PostgreSQL database that
demonstrates how the cost-based query planner switches between
sequential scans and B-tree index scans as indexes are created and
dropped on a ~500,000-row `listens` table. The app exposes an
interactive `EXPLAIN ANALYZE` page where indexes can be toggled live
and the resulting query plans inspected.

---

## Project Structure

```
DSCI_551_Project/
├── README.md                  This file
├── requirements.txt           Python dependencies
├── .env.example               Template for required environment variables
├── .gitignore                 Excludes secrets and generated data
│
├── schema.sql                 PostgreSQL schema (tables only; indexes toggled in-app)
├── setup_database.py          One-shot setup: createdb + schema + generate + load
├── generate_data.py           Synthetic dataset generator (users, tracks, listens)
├── load_data.py               Bulk-loads CSVs into PostgreSQL via COPY
│
├── spotify_liked_tracks.py    OPTIONAL: import real Spotify tracks
├── spotify_import.py          OPTIONAL: import your own real listening history
│
├── data/                      Generated CSVs land here (gitignored)
│
└── app/
    ├── app.py                 Flask application (5 routes including /explain)
    └── templates/             Jinja2 templates
```

---

## Prerequisites

* Python 3.10 or newer
* PostgreSQL 14 or newer, running locally and accepting connections
  for the user in your `.env` file
* `pip` for installing Python dependencies

The application has been tested with PostgreSQL 16 and Python 3.11.

---

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/mhrmich/DSCI_551_Project.git
cd DSCI_551_Project
```

### 2. (Recommended) Create a virtual environment

```bash
python -m venv .venv
source .venv/bin/activate          # macOS / Linux
.venv\Scripts\activate             # Windows
```

### 3. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and fill in your local PostgreSQL
credentials. The Spotify variables can be left blank -- they are only
needed for the optional real-data scripts (see **Optional: Real
Spotify Data** below).

```bash
cp .env.example .env
# then edit .env in your editor
```

Minimum required variables:

```
PGHOST=localhost
PGPORT=5432
PGUSER=postgres
PGPASSWORD=your_password_here
PGDATABASE=music_analytics
```

### 5. Run the one-shot setup

```bash
python setup_database.py
```

This single command:

1. Creates the `music_analytics` database (if it doesn't already exist).
2. Applies `schema.sql` to create the `users`, `tracks`, and `listens`
   tables.
3. Generates 1,000 synthetic users, 5,000 synthetic tracks, and
   500,000 synthetic listen events into `data/*.csv`.
4. Bulk-loads all three CSVs into PostgreSQL using `COPY`.
5. Runs `ANALYZE` so the planner has fresh statistics.

End-to-end this takes about 60-90 seconds on a laptop.

> **Manual alternative.** If you prefer, you can run the four steps
> separately:
>
> ```bash
> psql -U postgres -c "CREATE DATABASE music_analytics;"
> psql -U postgres -d music_analytics -f schema.sql
> python generate_data.py
> python load_data.py
> ```

### 6. Run the Flask application

```bash
python app/app.py
```

Then open **http://localhost:5000** in your browser.

---

## Reproducing the Results

After completing the setup above, the following actions reproduce the
key demonstrations described in the report:

1. **Browse a user's recent listens.** Navigate to
   `/user/1/recent` (or any user ID from 1 to 1000). With the index
   not yet created, the page is noticeably slow.
2. **Inspect the query plan.** Open `/explain` and select
   *Recent Listens for a User*. With the index `idx_listens_user_time`
   marked **DOES NOT EXIST**, click **Run EXPLAIN ANALYZE**. The plan
   shows a `Seq Scan` on `listens` followed by a `Sort`.
3. **Create the index live.** On the same page, click **Create**
   next to `idx_listens_user_time`. Re-run EXPLAIN ANALYZE. The plan
   now shows an `Index Scan` and the `Sort` node disappears, because
   the composite B-tree on `(user_id, played_at DESC)` already orders
   the leaf pages exactly the way the query needs.
4. **Try the negative case.** Switch to *Top Tracks Overall* and run
   EXPLAIN ANALYZE. No index can eliminate this query's full table
   scan, and the plan stays `Seq Scan` + `HashAggregate` regardless
   of which indexes exist.
5. **Try the simple lookup case.** Switch to *Track Popularity
   (Count by Track ID)* and toggle `idx_listens_track` on and off
   to watch the planner switch between sequential and index scans.

---

## Optional: Real Spotify Data

The standalone synthetic pipeline above does **not** require any
Spotify credentials. The two scripts below are optional enrichments
for users who want their own real Spotify data in the database.

### Obtaining Spotify API credentials

1. Sign in at https://developer.spotify.com/dashboard.
2. Click **Create app**. Give it any name and description.
3. Add this exact redirect URI to the app:
   `http://127.0.0.1:8888/callback`
4. Copy the resulting **Client ID** and **Client Secret** into
   your `.env` file:

   ```
   SPOTIFY_CLIENT_ID=your_client_id
   SPOTIFY_CLIENT_SECRET=your_client_secret
   ```

### `spotify_liked_tracks.py` -- populate `tracks` from your library

Replaces the synthetic tracks with every song from your Spotify Liked
Songs library:

```bash
python spotify_liked_tracks.py            # incremental import
python spotify_liked_tracks.py --reset    # wipe tracks first, then import
```

Run this **before** `generate_data.py` if you want the synthetic
listen events to reference real song names.

### `spotify_import.py` -- import your own listening history

Adds you as a real user (`user_id = 1` if the table is empty) and
inserts your most recent Spotify listening history with real
timestamps. Re-running the script accumulates new history without
duplicating events:

```bash
python spotify_import.py            # incremental import
python spotify_import.py --reset    # wipe and re-import all your events
```

---

## Secret Keys and Credentials

* **`.env` is gitignored** and must never be committed.
* `.env.example` shows every variable the project reads.
* PostgreSQL credentials (`PGUSER`, `PGPASSWORD`, etc.) are
  required -- without them the data-load and the Flask app cannot
  connect to the database. See **Setup -> step 4** above.
* Spotify credentials (`SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`)
  are optional -- they are only used by `spotify_liked_tracks.py`
  and `spotify_import.py`. The grader does NOT need Spotify
  credentials to run or evaluate the project.

If credentials are required for grading, please email me at
`mhrmich@usc.edu` and I will share working API credentials over a
secure channel.

---

## Data and Dataset Instructions

The `data/` directory is **gitignored** because the dataset is
generated automatically by the project pipeline. Running
`python setup_database.py` (or, equivalently,
`python generate_data.py` followed by `python load_data.py`)
produces the full dataset:

| File          | Rows     | Source                                    |
| ------------- | -------- | ----------------------------------------- |
| `users.csv`   | 1,000    | Faker -- synthetic usernames and emails   |
| `tracks.csv`  | 5,000    | Faker -- synthetic titles, artists, albums|
| `listens.csv` | 500,000  | Skewed random sampling over users/tracks  |

The listen distribution is intentionally skewed so that the top 10%
of users account for ~60% of all listens and the top 15% of tracks
receive ~70% of all plays. This makes per-user index queries
meaningful and gives the global aggregation a realistic shape.

The generators are seeded (`random.seed(42)`, `Faker.seed(42)`), so
re-running the pipeline produces the same dataset every time.

---

## Project Routes

| Route                        | What it does                                                  |
| ---------------------------- | ------------------------------------------------------------- |
| `/`                          | Home -- user lookup form                                      |
| `/user/<id>/recent`          | 20 most recent listens for the given user                     |
| `/user/<id>/stats`           | Top artists and top tracks for the given user                 |
| `/analytics/top_tracks`      | Most-played tracks across all users (full sequential scan)    |
| `/explain`                   | Pick a query, toggle indexes, run EXPLAIN ANALYZE live        |
| `/index/toggle`              | POST -- internal endpoint that creates/drops a named index    |

---

## Troubleshooting

* **`psycopg2.OperationalError: FATAL: password authentication failed`**
  Your `PGPASSWORD` in `.env` is wrong, or the user does not exist.
  Connect with `psql -U postgres` to confirm credentials.
* **`psycopg2.OperationalError: could not connect to server`**
  PostgreSQL is not running. On macOS: `brew services start postgresql`.
  On Linux: `sudo systemctl start postgresql`.
* **`generate_data.py` runs but `data/` is empty**
  The script writes to `data/` next to itself. If you moved the
  scripts, the path resolution may be off -- re-clone the repo.
* **EXPLAIN plans look the same with and without an index**
  Click **Create** for the relevant index, then re-run. If it still
  looks identical, run `ANALYZE listens;` in `psql` to refresh
  planner statistics.

---

## License

This project is for educational use as part of DSCI 551 at USC.
