"""Web app for the row shuffler: upload a CSV/Excel file or paste a Google Sheets link,
get the same file back with its rows in random order.

Run locally:  python app.py          (then open http://127.0.0.1:8000)
Production:   gunicorn app:app       (see Dockerfile)

Files are processed in memory and never written to disk.
"""

import io
import os
import re
import secrets
from pathlib import PurePath
from urllib.parse import quote

from flask import Flask, jsonify, request, send_file

import shuffler

MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "10"))
MIMETYPES = {
    "csv": "text/csv",
    "tsv": "text/tab-separated-values",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

app = Flask(__name__, static_folder="static", static_url_path="")
# The limit is for the file; the extra 64 KB leaves room for the other form fields.
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024 + 64 * 1024


def load_source():
    """Read the uploaded file or Google Sheets link. Returns (workbook, name to base the download on)."""
    upload = request.files.get("file")
    if upload and upload.filename:
        filename = re.split(r"[\\/]", upload.filename)[-1]  # some browsers send a full path
        return shuffler.read_file(filename, upload.read()), PurePath(filename).stem
    url = request.form.get("url", "").strip()
    if url:
        return shuffler.read_google_sheet(url, max_bytes=MAX_UPLOAD_MB * 1024 * 1024), "google_sheet"
    raise shuffler.ShuffleError("Choose a file or paste a Google Sheets link.")


def int_field(name, label):
    raw = request.form.get(name, "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        raise shuffler.ShuffleError(f"{label} must be a whole number.") from None


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/config")
def config():
    return jsonify(max_upload_mb=MAX_UPLOAD_MB)


@app.post("/api/sheets")
def sheets():
    book, _ = load_source()
    return jsonify(is_text=book.is_text,
                   sheets=[{"name": name, "rows": len(df)} for name, df in book.sheets.items()])


@app.post("/api/shuffle")
def shuffle():
    book, stem = load_source()
    sheet = request.form.get("sheet") or None
    fmt = (request.form.get("format") or book.default_format).lower()
    header_rows = int_field("header_rows", "Rows to keep at the top")
    seed = int_field("seed", "Seed")
    if seed is None:
        seed = secrets.randbelow(10**9)  # picked here so it can be shown and reused

    shuffled = shuffler.shuffle(book, sheet, 1 if header_rows is None else header_rows, seed)
    data = shuffler.write(book, fmt, sheet)

    name = f"{stem}_shuffled.{fmt}"
    response = send_file(io.BytesIO(data), mimetype=MIMETYPES[fmt], as_attachment=True, download_name=name)
    response.headers["X-Download-Name"] = quote(name)
    response.headers["X-Rows-Shuffled"] = str(sum(shuffled.values()))
    response.headers["X-Seed"] = str(seed)
    return response


@app.errorhandler(shuffler.ShuffleError)
def bad_input(error):
    return jsonify(error=str(error)), 400


@app.errorhandler(413)
def too_large(_):
    return jsonify(error=f"That file is too large. The limit is {MAX_UPLOAD_MB} MB."), 413


@app.errorhandler(500)
def server_error(_):
    return jsonify(error="Something went wrong on the server. Try again, or try a different file."), 500


@app.after_request
def security_headers(response):
    response.headers.setdefault(
        "Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", "8000")))
