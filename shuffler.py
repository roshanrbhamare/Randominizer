"""Row-shuffling logic shared by the command line tool (shuffle_rows.py) and the web app (app.py).

Sheets are read without header parsing, so every cell comes back exactly as written. The first
`header_rows` rows stay in place and every row below them is shuffled.
"""

import codecs
import csv
import io
import re
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import PurePath

import numpy as np
import pandas as pd

TEXT_SEPARATORS = {"csv": ",", "tsv": "\t"}
WORKBOOK_EXTS = {"xlsx", "xlsm", "xls", "ods"}
OUTPUT_FORMATS = (*TEXT_SEPARATORS, "xlsx")
# Matches normal links (/d/<id>/edit) and "Publish to web" links (/d/e/<id>/pubhtml).
GOOGLE_SHEET_RE = re.compile(r"docs\.google\.com/spreadsheets/d/(e/)?([\w-]+)")
MAX_UNZIPPED_BYTES = 150 * 1024 * 1024  # .xlsx/.ods files are zips; this stops zip bombs

NOT_SHARED = ("Couldn't open that Google Sheet. Share it as 'Anyone with the link can view', "
              "or download it as .xlsx and upload the file instead.")


class ShuffleError(Exception):
    """A problem with the input that the user can fix. The message is safe to show them."""


@dataclass
class Workbook:
    sheets: dict             # sheet name -> DataFrame of raw cell values, header rows included
    default_format: str      # "csv", "tsv" or "xlsx": what to write when no format is asked for
    encoding: str = "utf-8"  # used when writing CSV/TSV

    @property
    def is_text(self):
        """True for CSV/TSV input, which has a single unnamed sheet."""
        return self.default_format in TEXT_SEPARATORS


def is_google_sheet_url(text):
    return bool(GOOGLE_SHEET_RE.search(text))


def read_file(filename, data):
    ext = PurePath(filename).suffix.lower().lstrip(".")
    if ext in TEXT_SEPARATORS:
        return _read_text(data, ext)
    if ext in WORKBOOK_EXTS:
        # utf-8-sig so Excel shows accented text correctly if the result is saved as CSV.
        return Workbook(_read_workbook(data), "xlsx", "utf-8-sig")
    raise ShuffleError(f"Can't read '{filename}'. Use a .csv, .tsv, .xlsx, .xlsm, .xls or .ods file.")


def read_google_sheet(url, max_bytes=50 * 1024 * 1024):
    match = GOOGLE_SHEET_RE.search(url)
    if not match:
        raise ShuffleError("That isn't a Google Sheets link. It should start with "
                           "https://docs.google.com/spreadsheets/d/")
    if match.group(1):
        export_url = f"https://docs.google.com/spreadsheets/d/e/{match.group(2)}/pub?output=xlsx"
    else:
        export_url = f"https://docs.google.com/spreadsheets/d/{match.group(2)}/export?format=xlsx"
    try:
        with urllib.request.urlopen(export_url, timeout=60) as resp:
            data = resp.read(max_bytes + 1)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            raise ShuffleError(NOT_SHARED) from e
        raise ShuffleError(f"Google Sheets returned an error (HTTP {e.code}). Try again in a moment.") from e
    except OSError as e:  # network errors and timeouts
        raise ShuffleError("Couldn't reach Google Sheets. Try again in a moment.") from e
    if len(data) > max_bytes:
        raise ShuffleError(f"That sheet is larger than {max_bytes // 2**20} MB.")
    if not data.startswith(b"PK"):  # an .xlsx is a zip; anything else is a sign-in or error page
        raise ShuffleError(NOT_SHARED)
    return Workbook(_read_workbook(data), "xlsx", "utf-8-sig")


def _read_text(data, fmt):
    encoding = "utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8"
    try:
        text = data.decode(encoding)
    except UnicodeDecodeError:
        encoding, text = "latin-1", data.decode("latin-1")
    try:
        rows = [row for row in csv.reader(io.StringIO(text, newline=""), delimiter=TEXT_SEPARATORS[fmt]) if row]
    except csv.Error as e:
        raise ShuffleError(f"Couldn't parse the file: {e}") from e
    if not rows:
        raise ShuffleError("The file is empty.")
    # Kept as strings so values like 007 stay as written; short rows are padded with blanks.
    return Workbook({"Sheet1": pd.DataFrame(rows, dtype=object)}, fmt, encoding)


def _read_workbook(data):
    if data.startswith(b"PK"):
        try:
            unzipped = sum(info.file_size for info in zipfile.ZipFile(io.BytesIO(data)).infolist())
        except zipfile.BadZipFile as e:
            raise ShuffleError("That file looks damaged. Re-save it from Excel and try again.") from e
        if unzipped > MAX_UNZIPPED_BYTES:
            raise ShuffleError("That spreadsheet is too large to process.")
    try:
        return pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=object)
    except ImportError as e:  # e.g. xlrd isn't installed, needed for .xls
        raise ShuffleError(str(e)) from e
    except Exception as e:  # damaged or mislabelled files fail in many different ways
        raise ShuffleError("Couldn't read that file as a spreadsheet. "
                           "Check that it opens in Excel, then try again.") from e


def _target_sheet(book, sheet):
    """The sheet to work on, or None for all of them. CSV/TSV input ignores `sheet`."""
    if book.is_text or not sheet:
        return None
    if sheet not in book.sheets:
        raise ShuffleError(f"There's no sheet called '{sheet}'. Sheets: {', '.join(book.sheets)}")
    return sheet


def shuffle(book, sheet=None, header_rows=1, seed=None):
    """Shuffle rows below the first `header_rows`, in place. Returns {sheet name: rows shuffled}."""
    if header_rows < 0:
        raise ShuffleError("Rows to keep at the top can't be negative.")
    if seed is not None and seed < 0:
        raise ShuffleError("The seed must be 0 or more.")
    target = _target_sheet(book, sheet)
    rng = np.random.default_rng(seed)
    shuffled = {}
    for name, df in book.sheets.items():
        if target is None or name == target:
            head, body = df.iloc[:header_rows], df.iloc[header_rows:]
            book.sheets[name] = pd.concat([head, body.iloc[rng.permutation(len(body))]], ignore_index=True)
            shuffled[name] = len(body)
    return shuffled


def write(book, fmt=None, sheet=None):
    """Return the workbook as file bytes. CSV/TSV hold one sheet, so a multi-sheet workbook needs `sheet`."""
    fmt = (fmt or book.default_format).lower()
    target = _target_sheet(book, sheet)
    if fmt in TEXT_SEPARATORS:
        if target is None and len(book.sheets) > 1:
            raise ShuffleError(f"This workbook has {len(book.sheets)} sheets but a .{fmt} file holds one. "
                               "Pick a sheet, or download as .xlsx.")
        df = book.sheets[target] if target else next(iter(book.sheets.values()))
        return df.to_csv(sep=TEXT_SEPARATORS[fmt], header=False, index=False).encode(book.encoding)
    if fmt == "xlsx":
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            for name, df in book.sheets.items():
                df.to_excel(writer, sheet_name=name, header=False, index=False)
        return buffer.getvalue()
    raise ShuffleError(f"Can't save as .{fmt}. Choose {', '.join(OUTPUT_FORMATS)}.")
