# SatyaKhoj

SatyaKhoj helps a reviewer compare statements with digital records. It builds a timeline, plots locations and links possible contradictions to their source records. The reviewer makes the final decision.

## Run on Windows

1. Install 64-bit Python 3.13 with Python on PATH. Extract the project to a writable folder.
2. Double-click **Start-SatyaKhoj.cmd**. The first run requires internet access for Python dependencies and about 300 MB of model files. The launcher verifies the files against SHA-256 hashes in [models/assets.json](models/assets.json).
3. Open the address printed in the terminal. The launcher uses port 8792 by default and switches to a free port if another workspace is running. Keep the terminal open and press Ctrl+C to stop.

After setup the same launcher works offline. The local map is available without internet. Online map tiles require a connection and may reveal the area viewed to the tile provider.

## Try a case

Open the sample case and inspect a flagged statement. Follow the source reference to compare the timestamp and original text. Additional fictional inputs are in [demo](demo). The calibration note describes a clock adjustment for phone.csv.

## Data and limitations

This Flask and SQLite prototype runs on loopback and opens without sign-in by default. Use synthetic or approved test data only. Keep the local database, uploads, credentials and exports out of Git. Git ignore rules cannot detect personal information inside arbitrary text files.

OCR, speaker attribution and language analysis can miss context. City pins are approximate. A device record alone cannot establish who was present. Verify each finding before relying on it.

## Code guide

- server.py receives browser requests. records.py stores case data and compares time windows with linked records.
- ingest.py reads uploads. intelligence.py and language.py interpret statements and rank relevant messages.
- investigate.py handles the assistant and OCR. public/investigate.js builds the evidence graph. places.py and pin_lookup.py handle locations.
- public/ contains the browser interface. tests/ contains automated checks and synthetic evaluations.

## Tests

From the project root in PowerShell after setup, run

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -m tests.evaluate_multilingual
```

Browser tests also require Node.js, Chrome and playwright-core. These tools are optional for normal use.

```powershell
npm.cmd install --no-save --no-audit --no-fund playwright-core@1.66.1
.\.venv\Scripts\python.exe tests/browser/test_offline.py
.\.venv\Scripts\python.exe tests/browser/advanced_test.py
.\.venv\Scripts\python.exe tests/browser/pincheck.py
```

## Credits

See [AI.md](AI.md) for model sources and evaluation limits and [MAP.md](MAP.md) for GeoNames, DataMeet and map attribution. The public directory includes licenses for Leaflet, Lucide, Inter and IBM Plex Mono. Development included AI-assisted coding and testing.

## Render deployment

Use Python 3, the same region as your Render Postgres database and an empty root directory.
Set DATABASE_URL to the private database URL and SATYAKHOJ_PASSWORD to a unique password of 12–256 characters in Render. Keep both out of Git.
Build with **pip install -r requirements-render.txt && python prepare_assets.py**.
Start with **gunicorn server:app --bind 0.0.0.0:$PORT --workers 1 --timeout 180**.

Sign in as **Investigator**. The password initializes the account only once. Change it in the app after setup. Everyone using this login shares a workspace. Use fictional records only. The free instance may run out of memory on larger uploads or model inference. Local SQLite data stays on your computer.

For PostgreSQL tests, install requirements-render.txt and set TEST_POSTGRES_URL to a disposable PostgreSQL database on 127.0.0.1 with schema creation privileges. Run **python -m tests.postgres_check**.
