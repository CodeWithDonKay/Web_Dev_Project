"""Everything about SCORES: record one by hand, or import a whole CSV file.

THE SHAPE OF THE DATA IT MAINTAINS (scores.json)

    {
      "ST001": [ {"subject": "Mathematics", "score": 85},
                 {"subject": "Programming", "score": 91} ],
      "ST002": [ {"subject": "Biology",     "score": 74} ]
    }

WHY ARE SCORES IN A SEPARATE FILE FROM STUDENTS?
Because they change at different rates and have different shapes. A student has
exactly one name; a student has any number of scores. Keeping them apart means
importing 500 scores never risks corrupting a single student profile, and each
file stays small and readable. This is the same instinct behind separate tables
in a real database.

WHY DOES THIS MODULE IMPORT student_service?
Because the brief requires that a score can only be saved for a student who
actually exists. Rather than reading students.json itself (which would put
student knowledge in two places), it asks student_service. That gives us a
clean one-way dependency:

    score_service  ->  student_service  ->  json_store

One-way is the key word. student_service must never import score_service back,
or Python would hit a circular import and the app would refuse to start.
"""

from __future__ import annotations

from services import (
    DuplicateError,
    NotFoundError,
    ValidationError,
    clean_text,
    require_text,
)
from services import student_service
from storage import json_store
from utils import csv_loader
from utils.logger import get_logger

log = get_logger(__name__)


# --- Business rules -----------------------------------------------------
MIN_SCORE = 0
MAX_SCORE = 100

# The columns a score CSV must contain.
REQUIRED_CSV_COLUMNS = ("student_id", "subject", "score")


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate_subject(raw_value) -> str:
    """Clean a subject name and store it in Title Case.

    The Title Case is not cosmetic - it is what makes the reports work.
    If the file contains 'mathematics', 'Mathematics' and 'MATHEMATICS',
    Python treats them as three different subjects and the subject average
    would be computed three times over a third of the data each. Normalising
    on the way in means every subject aggregation later is trustworthy.
    """
    subject = require_text(raw_value, "Subject")

    if len(subject) < 2:
        raise ValidationError("Subject must be at least 2 characters long.")
    if not any(character.isalpha() for character in subject):
        raise ValidationError(f"'{subject}' is not a valid subject name.")
    return subject.title()


def validate_score(raw_value) -> int | float:
    """Convert a raw score to a number and check it is within 0-100.

    Handles the two things that go wrong with numeric input:

      1. It is not a number at all ("eighty", "", "9O" with a letter O).
         float() raises ValueError, which we catch and re-raise with a message
         a human can act on.
      2. It is a number but an impossible one (-5, 250).

    The `int` vs `float` step at the end is a small niceness: a whole number is
    stored as 85 rather than 85.0, which keeps the JSON file tidy, while 78.5
    is preserved exactly.
    """
    text = clean_text(raw_value)
    if not text:
        raise ValidationError("Score is required and cannot be blank.")

    try:
        number = float(text)
    except ValueError:
        raise ValidationError(
            f"'{raw_value}' is not a number. Scores must be numeric."
        ) from None

    if number != number:  # NaN is the only value not equal to itself
        raise ValidationError("Score must be a real number.")

    if not MIN_SCORE <= number <= MAX_SCORE:
        raise ValidationError(
            f"Score must be between {MIN_SCORE} and {MAX_SCORE} (you entered {text})."
        )

    number = round(number, 2)
    return int(number) if number.is_integer() else number


def _is_duplicate(existing_entries: list[dict], subject: str, score) -> bool:
    """Has this exact subject+score already been recorded for this student?

    OUR DEFINITION OF A DUPLICATE (a design decision worth stating out loud):
    the same student, the same subject AND the same score. We do not block a
    second Mathematics entry with a different score, because a student can
    legitimately sit two Mathematics tests. But an identical triple is almost
    always the same CSV imported twice, so we reject it.
    """
    return any(
        entry["subject"] == subject and entry["score"] == score
        for entry in existing_entries
    )


# ---------------------------------------------------------------------------
# Manual, single-score entry
# ---------------------------------------------------------------------------
def record_score(student_id, subject, score) -> dict:
    """Validate one score and append it to the student's list.

    Same disciplined order as register_student:
        validate -> confirm the student exists -> check duplicate ->
        mutate in memory -> save -> log
    """
    clean_id = student_service.validate_student_id(student_id)

    # Raises NotFoundError if the student is not registered. We let that
    # exception travel straight up to main.py rather than catching it here -
    # there is nothing useful we could do about it at this level.
    student = student_service.get_student(clean_id)

    clean_subject = validate_subject(subject)
    clean_score = validate_score(score)

    scores = json_store.load_scores()

    # setdefault() means "give me the list for this key, creating an empty one
    # if the key is new". It replaces the clumsier:
    #     if clean_id not in scores:
    #         scores[clean_id] = []
    #     entries = scores[clean_id]
    entries = scores.setdefault(clean_id, [])

    if _is_duplicate(entries, clean_subject, clean_score):
        log.warning("Rejected duplicate score %s / %s / %s.",
                    clean_id, clean_subject, clean_score)
        raise DuplicateError(
            f"{student['name']} already has a {clean_subject} score of {clean_score}."
        )

    entry = {"subject": clean_subject, "score": clean_score}
    entries.append(entry)
    json_store.save_scores(scores)

    log.info("Recorded score: %s (%s) - %s = %s.",
             clean_id, student["name"], clean_subject, clean_score)
    return entry


def get_scores(student_id) -> list[dict]:
    """Return one student's list of score entries (empty list if none yet)."""
    clean_id = clean_text(student_id).upper()
    return json_store.load_scores().get(clean_id, [])


def get_all_scores() -> dict:
    """Return the entire score database. Used by the reporting modules."""
    return json_store.load_scores()


# ---------------------------------------------------------------------------
# Batch import from CSV - the "score ingestion pipeline"
# ---------------------------------------------------------------------------
def _validate_import_row(row: dict) -> dict:
    """Validate one CSV row and return a clean {student_id, subject, score}.

    Pulled out into its own function so that import_scores_from_csv() below
    stays readable: the loop there is about *bookkeeping* (which rows passed,
    which failed), while this function is about *rules*. Mixing the two in one
    body is what makes import code turn into spaghetti.
    """
    student_id = student_service.validate_student_id(row.get("student_id"))

    if not student_service.student_exists(student_id):
        raise NotFoundError(f"student {student_id} is not registered")

    return {
        "student_id": student_id,
        "subject": validate_subject(row.get("subject")),
        "score": validate_score(row.get("score")),
    }


def import_scores_from_csv(file_path) -> dict:
    """Import many scores from a CSV file, row by row.

    THE CENTRAL DESIGN DECISION: one bad row must not stop the import.
    A 200-row file failing entirely because row 143 has a typo would be
    useless to a tutor. So we wrap each row in its own try/except: a failure
    records a reason and the loop moves on. This is often called being
    "fault tolerant" - we process what we can and report the rest precisely.

    THE SECOND DECISION: we save ONCE, at the end, not once per row.
    Writing the file 200 times would be 200x slower and would leave the data in
    a half-imported state if the program died midway. We build the complete new
    picture in memory, then commit it in a single atomic write.

    Returns a summary dictionary so the caller can report what happened:

        {"total": 8, "imported": 5, "rejected": 3,
         "errors": ["Row 4: score must be between 0 and 100 ...", ...]}

    Returning a summary rather than printing it keeps this module free of any
    CLI knowledge - main.py decides how to display it.
    """
    # Step 1 - read the raw rows. csv_loader raises plain built-in errors, so
    # we translate them into our own SchoolError family here. This is the
    # boundary where "a file problem" becomes "an application problem".
    try:
        rows = csv_loader.read_csv_rows(file_path, required_columns=REQUIRED_CSV_COLUMNS)
    except FileNotFoundError:
        raise NotFoundError(
            f"No CSV file found at '{file_path}'. Check the path and try again."
        ) from None
    except ValueError as error:
        raise ValidationError(str(error)) from None

    if not rows:
        raise ValidationError(
            f"'{file_path}' has a header row but no data rows to import."
        )

    scores = json_store.load_scores()

    imported = 0
    errors: list[str] = []

    # start=2 because row 1 of the file is the header, so the first data row is
    # line 2. Reporting the real line number is what lets a tutor open the file
    # and jump straight to the problem.
    for line_number, row in enumerate(rows, start=2):
        try:
            clean = _validate_import_row(row)
        except (ValidationError, NotFoundError) as error:
            # str(error) is the friendly message we wrote when raising it.
            errors.append(f"Row {line_number}: {error}")
            log.warning("CSV row %d rejected: %s", line_number, error)
            continue    # skip this row, keep going with the next

        entries = scores.setdefault(clean["student_id"], [])

        # This duplicate check sees BOTH the scores already on disk AND the
        # ones added earlier in this same loop, because `entries` is a live
        # reference into the `scores` dictionary we keep appending to. So a
        # file containing the same row twice is caught on the second one.
        if _is_duplicate(entries, clean["subject"], clean["score"]):
            errors.append(
                f"Row {line_number}: duplicate - {clean['student_id']} "
                f"already has {clean['subject']} = {clean['score']}"
            )
            log.warning("CSV row %d rejected as duplicate.", line_number)
            continue

        entries.append({"subject": clean["subject"], "score": clean["score"]})
        imported += 1

    # Step 3 - a single write, and only if something actually changed.
    if imported:
        json_store.save_scores(scores)

    summary = {
        "file": str(file_path),
        "total": len(rows),
        "imported": imported,
        "rejected": len(errors),
        "errors": errors,
    }

    log.info("CSV import finished for '%s': %d row(s) read, %d imported, %d rejected.",
             file_path, summary["total"], summary["imported"], summary["rejected"])
    return summary
