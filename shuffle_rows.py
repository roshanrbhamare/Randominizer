#!/usr/bin/env python3
"""Randomize the row order of a CSV/TSV file, Excel workbook, or Google Sheet.

Header rows stay at the top; every row below them is shuffled. Workbooks keep
all of their sheets: every sheet is shuffled, or only the one named with --sheet.

Examples:
    python shuffle_rows.py data.csv
    python shuffle_rows.py data.xlsx --seed 42
    python shuffle_rows.py data.xlsx --sheet Students -o students.csv
    python shuffle_rows.py "https://docs.google.com/spreadsheets/d/<id>/edit" -o out.xlsx

Requires pandas and openpyxl (plus xlrd for .xls, odfpy for .ods).
"""

import argparse
import sys
from pathlib import Path

import shuffler


def main():
    parser = argparse.ArgumentParser(
        description="Randomize the row order of a CSV/TSV, Excel workbook, or Google Sheet.",
        epilog=__doc__.split("\n\n", 2)[2], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input", help="a .csv/.tsv/.xlsx/.xlsm/.xls/.ods file, or a Google Sheets URL")
    parser.add_argument("-o", "--output",
                        help="output .csv, .tsv or .xlsx (default: <input>_shuffled next to the input)")
    parser.add_argument("--sheet", help="workbooks only: shuffle just this sheet; the others are copied unchanged")
    parser.add_argument("--header-rows", type=int, default=1, metavar="N",
                        help="top rows to keep in place (default 1; use 0 when there is no header)")
    parser.add_argument("--seed", type=int, help="random seed, to get the same order again")
    args = parser.parse_args()

    try:
        if shuffler.is_google_sheet_url(args.input):
            book = shuffler.read_google_sheet(args.input)
            default_out = Path("google_sheet_shuffled.xlsx")
        else:
            path = Path(args.input)
            if not path.is_file():
                sys.exit(f"File not found: {path}")
            book = shuffler.read_file(path.name, path.read_bytes())
            default_out = path.with_name(f"{path.stem}_shuffled.{book.default_format}")

        out = Path(args.output) if args.output else default_out
        shuffled = shuffler.shuffle(book, args.sheet, args.header_rows, args.seed)
        data = shuffler.write(book, out.suffix.lstrip("."), args.sheet)
    except shuffler.ShuffleError as e:
        sys.exit(str(e))

    for name, count in shuffled.items():
        print(f"Shuffled {count} rows" + ("" if book.is_text else f" in sheet '{name}'"))
    out.write_bytes(data)
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
