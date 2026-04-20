"""
app.py — Music Analytics Flask Application
DSCI 551 | PostgreSQL B-tree Indexing Demo | Matthew Hrmich

Routes:
    /                           Home — user lookup form
    /user/<id>/recent           20 most recent listens for a user
    /user/<id>/stats            Top artists and tracks for a user
    /analytics/top_tracks       Most played tracks across all users
    /explain                    EXPLAIN ANALYZE demo with index toggle
    /index/toggle               POST — create or drop a named index
"""

import os

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv
from flask import Flask, g, redirect, render_template, request, url_for

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

# 
app = Flask(__name__)
app.secret_key = os.urandom(24)

DB_CONFIG = {
    "host":     os.getenv("PGHOST",     "localhost"),
    "port":     int(os.getenv("PGPORT", "5432")),
    "user":     os.getenv("PGUSER",     "postgres"),
    "password": os.getenv("PGPASSWORD", ""),
    "dbname":   os.getenv("PGDATABASE", "music_analytics"),
}

# ── Database helpers ───────────────────────────────────────────────────────────

def get_db():
    """
    Returns a database connection for the current Flask application context. The connection is cached in `g` so that it can be reused across multiple requests without reopening.
    """
    if "db" not in g:
        g.db = psycopg2.connect(**DB_CONFIG)
    return g.db


# Ensure that the databse connection is properly closed at the end of the request
@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

# Helper functions for running queries and checking index existence
def query(sql, params=None):
    """
    Executes an SQL query with optional parameters and returns all results as a list of dictionaries
    """
    cur = get_db().cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute(sql, params or ())  # execute the query with parameters (if any are provided)
    return cur.fetchall() # returns a list of dicts, where each dict represents a row with column names as keys


def query_one(sql, params=None):
    """
    Executes an SQL query with optional parameters and returns a single result as a dictionary
    """
    cur = get_db().cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute(sql, params or ())
    return cur.fetchone()


def run_explain(sql, params=None):
    """Run EXPLAIN ANALYZE and return the plan as a list of strings."""
    cur = get_db().cursor()
    cur.execute("EXPLAIN ANALYZE " + sql, params or ())
    return [row[0] for row in cur.fetchall()]


def index_exists(index_name: str) -> bool:
    """Checks whether a named index currently exists on the listens table"""
    result = query_one(
        "SELECT 1 FROM pg_indexes WHERE tablename = 'listens' AND indexname = %s",
        (index_name,),
    )
    return result is not None


# ── Query definitions for the EXPLAIN page ────────────────────────────────────
# Each entry describes one demonstrable query and its associated index. These are the demo queries that users can select on the /explain page to see how indexes affect query plans and performance.
QUERIES = {

    # This query retrieves the 20 most recent listens for a given user_id, joining with the tracks table to get track details.
    # With a composite B-tree index on (user_id, played_at DESC), PostgreSQL can efficiently navigate to the relevant leaf node for that user and return rows in the correct order without needing an additional sort step.
    "recent_listens": {
        "label": "Recent Listens for a User",
        "description": (
            "Filters listens by user_id and sorts by played_at DESC. "
            "With a composite B-tree index on (user_id, played_at DESC), "
            "PostgreSQL can navigate directly to the user's leaf node and "
            "return rows in sorted order — no sort step needed."
        ),
        "sql": (
            "SELECT t.title, t.artist, l.played_at\n"
            "FROM listens l JOIN tracks t USING (track_id)\n"
            "WHERE l.user_id = %s\n"
            "ORDER BY l.played_at DESC\n"
            "LIMIT 20"
        ),
        "needs_user":  True,
        "needs_track": False,
        "index_name":  "idx_listens_user_time",
    },

    # This query aggregates play counts for each track across all users. 
    # Since it requires a full table scan and GROUP BY on the entire listens table, no index can optimize this query and it will always require a sequential scan.
    "top_tracks": {
        "label": "Top Tracks Overall (Aggregation)",
        "description": (
            "Aggregates play counts across all listen events with no per-user "
            "filter. No index can eliminate the full table scan needed for a "
            "global GROUP BY — this always uses a sequential scan."
        ),
        "sql": (
            "SELECT t.title, t.artist, COUNT(*) AS plays\n"
            "FROM listens l JOIN tracks t USING (track_id)\n"
            "GROUP BY t.title, t.artist\n"
            "ORDER BY plays DESC\n"
            "LIMIT 20"
        ),
        "needs_user":  False,
        "needs_track": False,
        "index_name":  None,
    },

    # This query counts how many times a specific track_id has been played across all users. 
    # With a B-tree index on track_id, PostgreSQL can quickly locate the relevant leaf node and count matching rows without scanning the entire listens table.
    "track_popularity": {
        "label": "Track Popularity (Count by Track ID)",
        "description": (
            "Counts how many times a single track has been played. "
            "A B-tree index on track_id lets PostgreSQL locate all matching "
            "rows directly instead of scanning the full listens table."
        ),
        "sql": "SELECT COUNT(*) AS plays FROM listens WHERE track_id = %s",
        "needs_user":  False,
        "needs_track": True,
        "index_name":  "idx_listens_track",
    },
}

INDEX_DDL = {
    "idx_listens_user_time": (
        "CREATE INDEX idx_listens_user_time ON listens (user_id, played_at DESC)"
    ),
    "idx_listens_track": (
        "CREATE INDEX idx_listens_track ON listens (track_id)"
    ),
}

# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/")
def home():
    return render_template("home.html")


@app.route("/user/<int:user_id>/recent")
def user_recent(user_id):
    user = query_one("SELECT * FROM users WHERE user_id = %s", (user_id,))
    if not user:
        return f"User {user_id} not found.", 404

    listens = query(
        """
        SELECT t.title, t.artist, t.album, l.played_at, l.play_source
        FROM listens l
        JOIN tracks t USING (track_id)
        WHERE l.user_id = %s
        ORDER BY l.played_at DESC
        LIMIT 20
        """,
        (user_id,),
    )
    return render_template("user_recent.html", user=user, listens=listens)


@app.route("/user/<int:user_id>/stats")
def user_stats(user_id):
    user = query_one("SELECT * FROM users WHERE user_id = %s", (user_id,))
    if not user:
        return f"User {user_id} not found.", 404

    total = query_one(
        "SELECT COUNT(*) AS total FROM listens WHERE user_id = %s", (user_id,)
    )
    top_artists = query(
        """
        SELECT t.artist, COUNT(*) AS plays
        FROM listens l JOIN tracks t USING (track_id)
        WHERE l.user_id = %s
        GROUP BY t.artist
        ORDER BY plays DESC
        LIMIT 10
        """,
        (user_id,),
    )
    top_tracks = query(
        """
        SELECT t.title, t.artist, COUNT(*) AS plays
        FROM listens l JOIN tracks t USING (track_id)
        WHERE l.user_id = %s
        GROUP BY t.title, t.artist
        ORDER BY plays DESC
        LIMIT 10
        """,
        (user_id,),
    )
    return render_template(
        "user_stats.html",
        user=user,
        total=total["total"],
        top_artists=top_artists,
        top_tracks=top_tracks,
    )


@app.route("/analytics/top_tracks")
def top_tracks():
    tracks = query(
        """
        SELECT t.title, t.artist, t.genre, COUNT(*) AS plays
        FROM listens l JOIN tracks t USING (track_id)
        GROUP BY t.track_id, t.title, t.artist, t.genre
        ORDER BY plays DESC
        LIMIT 20
        """
    )
    return render_template("top_tracks.html", tracks=tracks)


@app.route("/explain", methods=["GET", "POST"])
def explain():
    query_type = (
        request.form.get("query_type")
        or request.args.get("query_type")
        or "recent_listens"
    )
    user_id  = request.form.get("user_id",  "1")
    track_id = request.form.get("track_id", "1")
    selected = QUERIES.get(query_type, QUERIES["recent_listens"])

    idx_status = {name: index_exists(name) for name in INDEX_DDL}

    plan = None
    if request.method == "POST" and "run_explain" in request.form:
        try:
            if selected["needs_user"]:
                plan = run_explain(selected["sql"], (int(user_id),))
            elif selected["needs_track"]:
                plan = run_explain(selected["sql"], (int(track_id),))
            else:
                plan = run_explain(selected["sql"])
        except Exception as e:
            plan = [f"Error running EXPLAIN ANALYZE: {e}"]

    return render_template(
        "explain.html",
        queries=QUERIES,
        query_type=query_type,
        selected=selected,
        plan=plan,
        idx_status=idx_status,
        user_id=user_id,
        track_id=track_id,
    )


@app.route("/index/toggle", methods=["POST"])
def toggle_index():
    index_name = request.form.get("index_name")
    query_type = request.form.get("query_type", "recent_listens")

    if index_name not in INDEX_DDL:
        return "Unknown index.", 400

    # DDL must run outside a transaction block — use a separate autocommit connection
    conn = psycopg2.connect(**DB_CONFIG)
    conn.autocommit = True
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT 1 FROM pg_indexes WHERE tablename = 'listens' AND indexname = %s",
            (index_name,),
        )
        exists = cur.fetchone() is not None
        if exists:
            cur.execute(f"DROP INDEX {index_name}")
        else:
            cur.execute(INDEX_DDL[index_name])
    finally:
        conn.close()

    return redirect(url_for("explain", query_type=query_type))


if __name__ == "__main__":
    app.run(debug=True)
