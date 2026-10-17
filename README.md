# Row Shuffler

Put the rows of a CSV, Excel file or Google Sheet in random order. Header rows stay on top.
It comes as a web app (Flask backend + plain HTML/JS frontend) and a command line tool.

| File | What it is |
| --- | --- |
| `shuffler.py` | Reading, shuffling and writing spreadsheets; used by both the web app and the CLI |
| `app.py` | Flask backend: serves the page and the `/api/*` endpoints |
| `static/` | The page (`index.html`, `style.css`, `app.js`) |
| `shuffle_rows.py` | Command line tool |
| `Dockerfile`, `render.yaml` | Deployment |

Supported input: `.csv`, `.tsv`, `.xlsx`, `.xlsm`, `.xls`, `.ods`, and Google Sheets links shared as
"Anyone with the link can view". Output: `.csv`, `.tsv` or `.xlsx`.

## Run locally

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:8000.

## Deploy

The app is one Docker container that listens on `$PORT` (default 8000). It stores nothing, so it
needs no database or disk.

**Render** (free tier available): push this folder to a GitHub repo, then in Render choose
**New → Blueprint** and pick the repo. `render.yaml` sets everything up.

**Railway / Fly.io / Google Cloud Run / any VPS**: point the service at the repo or build the image:

```bash
docker build -t row-shuffler .
docker run -p 8000:8000 row-shuffler
```

### Settings

| Environment variable | Default | Meaning |
| --- | --- | --- |
| `MAX_UPLOAD_MB` | `10` | Largest file (or Google Sheet download) accepted |
| `PORT` | `8000` | Port to listen on; most hosts set this for you |

## API

Both endpoints take `multipart/form-data` with either `file` (an upload) or `url` (a Google Sheets link).

- `POST /api/sheets`: lists the sheets and their row counts.
  Returns `{"is_text": false, "sheets": [{"name": "Sheet1", "rows": 120}]}`.
- `POST /api/shuffle`: returns the shuffled file as a download. Optional fields:
  `sheet` (shuffle only this sheet), `header_rows` (default 1), `format` (`csv`, `tsv` or `xlsx`;
  default is the input's format, and `xlsx` for Excel and Google Sheets), and `seed` (to repeat an order).
  The response headers `X-Rows-Shuffled` and `X-Seed` report what was done.

Errors come back as `{"error": "message"}` with status 400 (bad input) or 413 (file too large).

```bash
curl -F file=@data.csv -F seed=42 -o shuffled.csv http://127.0.0.1:8000/api/shuffle
```

## Command line

```bash
python shuffle_rows.py data.xlsx --sheet Students --seed 42 -o students.csv
```

Run `python shuffle_rows.py --help` for all options.

## Notes

- CSV values are kept exactly as written, including leading zeros like `007`.
- Excel output keeps cell values but not formatting (colours, column widths). Formula cells keep
  the value Excel last saved for them.
