"""Read a CSV file and hand back clean rows. Nothing more.

WHERE THIS SITS IN THE PIPELINE

    CSV file on disk
        |
        |  csv_loader.py   <- YOU ARE HERE: open it, read it, tidy the headers
        v
    list of dictionaries
        |
        |  score_service.py  <- validates each row, rejects bad ones
        v
    scores.json

Notice the split. This module answers "what does the file say?" and refuses to
answer "is 250 a valid score?". It does not know what a student is. That means
we could reuse it tomorrow to import teachers or timetables without changing a
line - and it also means score_service can be tested with a hand-written list
of dictionaries, no file needed.
"""

from __future__ import annotations

import csv

from utils.logger import get_logger

log = get_logger(__name__)


def read_csv_rows(file_path, required_columns: tuple | None = None) -> list[dict]:
    """Read a CSV file into a list of dictionaries.

    Given this file:

        student_id,subject,score
        ST001,Mathematics,85
        ST002,Programming,91

    it returns:

        [{"student_id": "ST001", "subject": "Mathematics", "score": "85"},
         {"student_id": "ST002", "subject": "Programming", "score": "91"}]

    IMPORTANT: every value comes back as a STRING - "85", not 85. A CSV file is
    plain text and has no idea what a number is. Converting text to numbers is
    part of validation, so score_service does it, not us.

    Arguments:
        file_path        - path to the .csv file
        required_columns - column names the file must contain, e.g.
                           ("student_id", "subject", "score")

    Raises:
        FileNotFoundError - the path does not exist
        ValueError        - the file is empty or missing required columns

    We raise plain built-in exceptions here rather than our own SchoolError
    types, because this module lives in `utils` and should stay independent of
    the services package. score_service catches them and translates them into
    friendly application errors - that translation is its job, not ours.
    """
    try:
        # encoding="utf-8-sig" quietly strips the invisible "byte order mark"
        # that Excel puts at the start of files it saves as CSV. Without it the
        # first header becomes "﻿student_id" and every lookup for
        # "student_id" mysteriously fails. This is a real-world trap.
        #
        # newline="" is what the csv module's documentation asks for; it stops
        # rows breaking apart when a field itself contains a line break.
        with open(file_path, "r", encoding="utf-8-sig", newline="") as file_handle:

            # DictReader reads the first line as headers and gives every later
            # row back as a dict keyed by those headers. The alternative,
            # csv.reader, would give us bare lists where we would address
            # columns by number (row[0], row[1]) - fragile, because reordering
            # the columns in the file would silently break the import.
            reader = csv.DictReader(file_handle)

            if reader.fieldnames is None:
                raise ValueError(f"'{file_path}' is empty - there is no header row to read.")

            # Tidy the headers: " Student ID " -> "student_id".
            # Doing this once here means the rest of the app can rely on exact
            # lowercase names and a stray capital letter cannot break the import.
            headers = [
                (name or "").strip().lower().replace(" ", "_")
                for name in reader.fieldnames
            ]
            reader.fieldnames = headers

            if required_columns:
                missing = [column for column in required_columns if column not in headers]
                if missing:
                    raise ValueError(
                        f"'{file_path}' is missing required column(s): {', '.join(missing)}. "
                        f"Found: {', '.join(headers)}."
                    )

            rows = []
            for row in reader:
                # Skip completely blank lines, which text editors love to add
                # at the end of files.
                if not any((value or "").strip() for value in row.values()):
                    continue
                # Strip whitespace from every value so " ST001 " matches "ST001".
                rows.append({
                    key: (value or "").strip()
                    for key, value in row.items()
                    if key is not None
                })

    except FileNotFoundError:
        log.error("CSV import failed: file not found at '%s'.", file_path)
        raise
    except UnicodeDecodeError as error:
        log.error("CSV import failed: '%s' is not readable as text (%s).", file_path, error)
        raise ValueError(
            f"'{file_path}' does not look like a text/CSV file. "
            "If you exported it from Excel, choose 'CSV UTF-8' and try again."
        ) from error
    except OSError as error:
        log.error("CSV import failed: could not open '%s' (%s).", file_path, error)
        raise

    log.info("Read %d data row(s) from '%s'.", len(rows), file_path)
    return rows
