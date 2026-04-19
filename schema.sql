-- ============================================================
-- DSCI 551 Project — Music Analytics Schema
-- PostgreSQL: B-tree Indexing & Query Planner
-- ============================================================

-- Drop tables if re-running setup
DROP TABLE IF EXISTS listens;
DROP TABLE IF EXISTS tracks;
DROP TABLE IF EXISTS users;

-- Users table
-- Represents listeners on the platform.
CREATE TABLE users (
    user_id     SERIAL PRIMARY KEY,
    username    VARCHAR(100) NOT NULL,
    email       VARCHAR(150) NOT NULL UNIQUE,
    created_at  TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Tracks table
-- Represents songs available on the platform.
CREATE TABLE tracks (
    track_id    SERIAL PRIMARY KEY,
    title       VARCHAR(200) NOT NULL,
    artist      VARCHAR(150) NOT NULL,
    album       VARCHAR(200),
    duration_ms INT NOT NULL,           -- song length in milliseconds
    genre       VARCHAR(80)
);

-- Listens table
-- Each row is one listen event: a user played a track at a given time.
-- This is the large table (~500k rows) used for all major query demonstrations.
CREATE TABLE listens (
    listen_id   BIGSERIAL PRIMARY KEY,
    user_id     INT NOT NULL REFERENCES users(user_id),
    track_id    INT NOT NULL REFERENCES tracks(track_id),
    played_at   TIMESTAMP NOT NULL,
    play_source VARCHAR(50)             -- e.g. 'search', 'playlist', 'radio'
);

-- ============================================================
-- INDEXES  (created AFTER bulk load for performance)
-- Run these manually during the demo to show before/after plans.
-- The load script does NOT create these automatically.
-- ============================================================

-- Index used by Operation 1: recent listens per user
-- CREATE INDEX idx_listens_user_time ON listens (user_id, played_at DESC);

-- Index used by Operation 3: top tracks aggregation
-- CREATE INDEX idx_listens_track ON listens (track_id);
