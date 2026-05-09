-- ============================================================
-- DSCI 551 Project -- Music Analytics Schema
-- PostgreSQL: B-tree Indexing & Query Planner
--
-- Apply with:
--     psql -U postgres -d music_analytics -f schema.sql
-- (or run setup_database.py to do everything in one shot)
-- ============================================================

-- Drop tables in reverse FK order so re-running setup is idempotent.
DROP TABLE IF EXISTS listens;
DROP TABLE IF EXISTS tracks;
DROP TABLE IF EXISTS users;

-- Users -- listeners on the platform.
CREATE TABLE users (
    user_id     SERIAL       PRIMARY KEY,
    username    VARCHAR(100) NOT NULL,
    email       VARCHAR(150) NOT NULL UNIQUE,
    created_at  TIMESTAMP    NOT NULL DEFAULT NOW()
);

-- Tracks -- songs available on the platform.
CREATE TABLE tracks (
    track_id    SERIAL       PRIMARY KEY,
    title       VARCHAR(200) NOT NULL,
    artist      VARCHAR(150) NOT NULL,
    album       VARCHAR(200),
    duration_ms INT          NOT NULL,
    genre       VARCHAR(80)
);

-- Listens -- one row per listen event.
-- This is the large table (~500k rows) used for all major
-- query demonstrations on the /explain page.
CREATE TABLE listens (
    listen_id   BIGSERIAL    PRIMARY KEY,
    user_id     INT          NOT NULL REFERENCES users(user_id),
    track_id    INT          NOT NULL REFERENCES tracks(track_id),
    played_at   TIMESTAMP    NOT NULL,
    play_source VARCHAR(50)
);

-- ============================================================
-- INDEXES
-- These are deliberately COMMENTED OUT. The /explain page in
-- the Flask app creates and drops them interactively so you
-- can see the query planner switch between Sequential Scan and
-- Index Scan on demand. To pre-create them, uncomment and re-run.
-- ============================================================

-- Recent listens per user:
-- CREATE INDEX idx_listens_user_time ON listens (user_id, played_at DESC);

-- Track popularity:
-- CREATE INDEX idx_listens_track ON listens (track_id);
