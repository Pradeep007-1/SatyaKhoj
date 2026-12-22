# SatyaKhoj

SatyaKhoj helps a reviewer compare statements with digital records. It builds a timeline, plots locations and links possible contradictions to their source records. The reviewer makes the final decision.

## Run on Windows

1. Install 64-bit Python 3.13 with Python on PATH. Extract the project to a writable folder.
2. Double-click **Start-SatyaKhoj.cmd**. The first run requires internet access for Python dependencies and about 300 MB of model files. The launcher verifies the files against SHA-256 hashes in [models/assets.json](models/assets.json).
3. Open the address printed in the terminal. The launcher uses port 8792 by default and switches to a free port if another workspace is running. Keep the terminal open and press Ctrl+C to stop.

After setup the same launcher works offline. The local map is available without internet. Online map tiles require a connection and may reveal the area viewed to the tile provider.

## Try a case

New workspaces start empty. Select **New case** to begin. You can use fictional inputs from [demo](demo). The calibration note describes a clock adjustment for phone.csv.

## Importing evidence

Open **Evidence vault → Add evidence**. Choose files with the same device attribution. Use separate uploads for different sources. Check the dates and speaker labels before linking anything. Leave the subject link unverified when ownership is unclear.

| Input | What you can inspect |
| --- | --- |
| EML, MBOX | MIME headers, plain text or HTML converted to text, message ID and attachment metadata. MBOX uses unescaped line-start `From ` envelope separators and includes message number and byte offset. Up to 200 messages. |
| MSG | Ordinary Outlook compound mail with MAPI Unicode or ANSI properties, plain or HTML body, sender, recipients, available timestamps and attachment names, types and sizes. No RTF decoding, decryption or embedded message processing. |
| TXT | Timestamped chat lines such as `18/12/26, 8:15 PM - Mira: At the gate`. One timestamped line per message. Check skipped lines for continuations. |
| CSV, JSON | Existing location history, calls, receipts and device records. For messages include a body, a participant and a time. Example CSV headers are `timestamp,sender,receiver,message,direction`. JSON accepts an array or a list under `messages`, `sms` or `records`. Use UTF-8 or UTF-16 with a BOM. |
| XML | Android SMS Backup & Restore `smses/sms` with address, body and type attributes. Preserves contact, direction and available date fields. MMS and other child elements are skipped. DTDs and XML entities are blocked. |
| JPG, JPEG, PNG, WebP, BMP, TIFF | First image only. Dimensions, selected EXIF fields, GPS when available and English/Hindi OCR. An EXIF capture time can place a photo on the timeline. Use **Read screenshot or receipt** for manual transcription review. |
| MP4, MOV, AVI, MKV, WebM | First playable non-cover video track in supported containers. FFmpeg decodes frames. Each selected frame records its index (starting at zero), presentation timestamp, time base, relative seconds and OCR text. No audio, transcription, face recognition or scene interpretation. |

Use **Details** for the file and **Source inspection** for a record. No attachment is opened for content analysis. Body text is capped at 32,000 characters per email and OCR at 4,000 characters per image or sampled frame. Original downloads retain all bytes. The OCR preview is a converted processing copy. Frames are decoded transiently and can be located in the original by their timestamps. No extracted video or attachment files are published.

### Time and review

- Explicit offsets and Unix seconds or milliseconds are converted to the case time zone. Naive date-times use case time. Use ISO dates or DD/MM/YYYY. A time alone does not establish a date.
- Enter the video start in case time when known. Otherwise the container creation tag, if usable, is an unverified estimate. A creation tag may reflect an export. Check it against the source before using the timeline. Frame offsets are measured from the first decoded presentation time.
- Without an absolute time, records appear in **Details → Outside timeline** and exact search. The API returns them in `undated` separately from `events`. They do not enter time-based comparisons, map playback, the graph or semantic ranking. Reimporting identical bytes triggers duplicate protection. Supply a known start on the first upload.
- Ctrl+K searches the active case for extracted text, metadata and references. For dated records the existing language models can suggest entities and relevant records within their input limits. Text leads and OCR remain contextual. They cannot by themselves establish device presence, ownership or guilt.
- An import is atomic on a fatal error or duplicate. Supported files with some unreadable rows can still be accepted. Check skipped counts and references in Details. Verification compares the stored bytes to their registration SHA-256. It cannot establish original authenticity or a complete chain of custody.

### Operating limits

The request cap remains 12 MiB including multipart overhead. Use up to 16 files, six images, one video, 5,000 records and 10 MiB of extracted JSON per batch. Images are limited to 18 megapixels and 12,000 pixels per side. Clips are limited to 120 seconds, 3,600 decoded frames, 120 fps, 2,073,600 pixels per frame and 2,048 pixels on either side. Use a whole sampling interval of 1–120 seconds (default 5). Increase it for longer clips to stay within 12 samples. Sampling takes the first actual frame at or after each target. Unsupported codecs, unreadable timing or limits may cause an import to fail.

Install requirements with the existing launcher. PyAV wheels include FFmpeg libraries on the tested Windows platform. No separate FFmpeg CLI is needed. The worker requires permission to start a Python subprocess and a writable temporary directory. It takes a private processing copy, decodes sequentially with one codec thread and times out after 60 seconds. The parent still handles the bounded original in memory for database storage. This is process isolation, not a security sandbox. Use a hardened isolated worker before accepting hostile media. Large or high-volume video requires separate object storage, queued workers and resource controls before increasing the limit. Test peak memory and request time on the target host before enabling media for a public deployment.

## Data and limitations

This Flask and SQLite prototype runs on loopback and opens without sign-in by default. Use synthetic or approved test data only. Keep the local database, uploads, credentials and exports out of Git. Git ignore rules cannot detect personal information inside arbitrary text files.

OCR, speaker attribution and language analysis can miss context. City pins are approximate. A device record alone cannot establish who was present. Verify each finding before relying on it.

## Code guide

- server.py receives browser requests. records.py stores case data and compares time windows with linked records.
- ingest.py reads uploads. intelligence.py and language.py interpret statements and rank relevant messages.
- investigate.py handles the assistant and OCR. public/investigate.js builds the evidence graph. places.py and pin_lookup.py handle locations.
- messages.py reads mail and SMS. media.py extracts image metadata and coordinates video_worker.py.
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
