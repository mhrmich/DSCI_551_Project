# Music Listening Analytics — DSCI 551 Project
**Matthew Hrmich | PostgreSQL: B-tree Indexing & Query Planner**

## Project Structure
```
music_analytics/
├── README.md
├── requirements.txt
├── sql/
│   ├── schema.sql          # Table definitions
│   └── setup.sql           # Full DB setup (drop + create + index)
├── scripts/
│   ├── generate_data.py    # Synthetic dataset generator
│   └── load_data.py        # Loads generated CSVs into PostgreSQL
├── data/                   # Generated CSVs land here (gitignore large files)
└── app/
    └── app.py              # Flask web application
```

## Prerequisites
- Python 3.10+
- PostgreSQL installed and running locally
- `pip install -r requirements.txt`

## Setup (run once)

### 1. Create the database
```bash
psql -U postgres -c "CREATE DATABASE music_analytics;"
```

### 2. Apply the schema
```bash
psql -U postgres -d music_analytics -f sql/schema.sql
```

### 3. Generate synthetic data
```bash
python scripts/generate_data.py
```
This creates `data/users.csv`, `data/tracks.csv`, `data/listens.csv`.
Default: 1,000 users, 5,000 tracks, 500,000 listen events.

### 4. Load data into PostgreSQL
```bash
python scripts/load_data.py
```

### 5. Run the app
```bash
python app/app.py
```
Then open http://localhost:5000

## Environment Variables (optional)
Set these if your PostgreSQL config differs from defaults:
```
PGHOST=localhost
PGPORT=5432
PGUSER=postgres
PGPASSWORD=your_password
PGDATABASE=music_analytics
```
