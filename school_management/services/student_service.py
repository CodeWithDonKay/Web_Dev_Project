"""Everything about STUDENT PROFILES: register, fetch, update, filter.

This module owns the student side of the system and nothing else. It does not
read CSV files, does not calculate averages, and never calls input(). Those are
other modules' jobs. Keeping that boundary is what makes the code easy to test
and easy to change.

THE SHAPE OF THE DATA IT MAINTAINS (students.json)

    {
      "ST001": {
        "student_id": "ST001",
        "name":       "Amina Yusuf",
        "department": "Computer Science",
        "level":      "200"
      },
      ...
    }

WHY A DICTIONARY AND NOT A LIST?
Because the student ID is how we look students up, and a dict lookup by key is
instant - `students["ST001"]` - no matter whether there are 10 students or
10,000. With a list we would have to scan every record every time. The ID is
stored *both* as the key and inside the record so that a single record still
makes sense on its own once we pull it out of the dictionary.
"""

from __future__ import annotations

import re

from services import (
    DuplicateError,
    NotFoundError,
    ValidationError,
    clean_text,
    require_text,
)
from storage import json_store
from utils.logger import get_logger

log = get_logger(__name__)


# --- Business rules, written once, at the top, where they are easy to find ---

# The levels a Nigerian-style university uses. Kept as strings because the
# brief's example file stores "200", not 200, and mixing the two types would
# make comparisons fail silently ("200" == 200 is False).
VALID_LEVELS = ("100", "200", "300", "400", "500")

# A student ID is letters followed by digits: ST001, S1002, ABC12345.
#   ^          start of the text (nothing allowed before)
#   [A-Z]{1,3} one to three capital letters
#   [0-9]{3,6} three to six digits
#   $          end of the text (nothing allowed after)
# Anchoring with ^ and $ matters: without them "junk ST001 junk" would pass.
STUDENT_ID_PATTERN = re.compile(r"^[A-Z]{1,3}[0-9]{3,6}$")

# Names and departments: letters, spaces, hyphens, apostrophes and periods, so
# "Ngozi Okonkwo-Bello", "O'Brien" and "B.Sc Physics" all survive, while
# "12345" does not.
NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z .'\-]*$")

# The fields a user is allowed to change with the update flow. student_id is
# deliberately absent - see update_student() for why.
EDITABLE_FIELDS = ("name", "department", "level")


# ---------------------------------------------------------------------------
# Validation helpers (one small function per field)
#
# Why split validation into four functions instead of one big one?
#   * Each has a single, obvious job and can be read in five seconds.
#   * update_student() can reuse exactly the ones it needs and skip the rest.
#   * Each produces its own precise error message, so the user is told which
#     field is wrong, not just "invalid input".
# Each one RETURNS the cleaned value, so validating and normalising happen
# together and a caller cannot accidentally save the un-cleaned version.
# ---------------------------------------------------------------------------
def validate_student_id(raw_value) -> str:
    """Clean and check a student ID. Returns it in upper case."""
    student_id = require_text(raw_value, "Student ID").upper().replace(" ", "")

    if not STUDENT_ID_PATTERN.match(student_id):
        raise ValidationError(
            f"'{student_id}' is not a valid Student ID. "
            "Use 1-3 letters followed by 3-6 digits, e.g. ST001."
        )
    return student_id


def validate_name(raw_value) -> str:
    """Clean and check a full name."""
    name = require_text(raw_value, "Name")

    if len(name) < 2:
        raise ValidationError("Name must be at least 2 characters long.")
    if not NAME_PATTERN.match(name):
        raise ValidationError(
            f"'{name}' is not a valid name. "
            "Use letters, spaces, hyphens or apostrophes only."
        )
    return name


def validate_department(raw_value) -> str:
    """Clean and check a department, storing it in Title Case.

    Title Case is applied on purpose. If one record says 'computer science' and
    another says 'Computer Science', filtering by department would return half
    the students and the bug would be very hard to spot. Normalising on the way
    IN means every later comparison is reliable.
    """
    department = require_text(raw_value, "Department")

    if len(department) < 2:
        raise ValidationError("Department must be at least 2 characters long.")
    if not NAME_PATTERN.match(department):
        raise ValidationError(
            f"'{department}' is not a valid department name. Use letters and spaces."
        )
    return department.title()


def validate_level(raw_value) -> str:
    """Clean and check a level against the allowed list."""
    level = require_text(raw_value, "Level").replace("L", "").replace("l", "")

    if level not in VALID_LEVELS:
        allowed = ", ".join(VALID_LEVELS)
        raise ValidationError(
            f"Level must be one of: {allowed} (you entered '{raw_value}')."
        )
    return level


def build_student_record(student_id, name, department, level) -> dict:
    """Validate all four fields and assemble one clean student dictionary.

    Having this as its own function means registration and update share the
    exact same rules - there is no second copy of the field list to drift out
    of sync.
    """
    return {
        "student_id": validate_student_id(student_id),
        "name": validate_name(name),
        "department": validate_department(department),
        "level": validate_level(level),
    }


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------
def register_student(student_id, name, department, level) -> dict:
    """Validate a new student and save them to students.json.

    The order of operations is deliberate and worth memorising:

        1. VALIDATE  - reject bad input before touching anything
        2. CHECK     - reject a duplicate ID
        3. MUTATE    - only now change the in-memory data
        4. PERSIST   - write to disk
        5. LOG       - record what happened

    Validating first means a rejected registration leaves the database exactly
    as it was. We never write a half-correct record and try to fix it later.
    """
    record = build_student_record(student_id, name, department, level)   # 1
    students = json_store.load_students()

    if record["student_id"] in students:                                 # 2
        log.warning("Rejected duplicate registration for ID %s.", record["student_id"])
        raise DuplicateError(
            f"Student ID {record['student_id']} is already registered "
            f"to {students[record['student_id']]['name']}."
        )

    students[record["student_id"]] = record                              # 3
    json_store.save_students(students)                                   # 4
    log.info("Registered student %s (%s, %s, level %s).",                # 5
             record["student_id"], record["name"],
             record["department"], record["level"])
    return record


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------
def find_student(student_id) -> dict | None:
    """Return a student's record, or None if there is no such student.

    Use this when "not found" is a normal, expected outcome you want to handle
    yourself - for example when checking whether an ID is free.
    """
    students = json_store.load_students()
    return students.get(clean_text(student_id).upper())


def get_student(student_id) -> dict:
    """Return a student's record, or raise NotFoundError.

    Use this when the student MUST exist for the operation to make sense.

    Two functions for one lookup is not duplication - they express two
    different intentions, and having both means callers never have to write
    `if student is None: raise ...` over and over.
    """
    student = find_student(student_id)
    if student is None:
        clean_id = clean_text(student_id).upper()
        log.warning("Lookup failed: no student with ID %s.", clean_id)
        raise NotFoundError(f"No student found with ID {clean_id}.")
    return student


def list_students() -> list[dict]:
    """Return every student as a list, sorted by ID for stable display."""
    students = json_store.load_students()
    return sorted(students.values(), key=lambda student: student["student_id"])


def filter_students(department=None, level=None, name_contains=None) -> list[dict]:
    """Return the students matching every filter that was supplied.

    All three arguments default to None meaning "do not filter on this". So:

        filter_students()                          -> everybody
        filter_students(level="200")               -> all 200 level students
        filter_students(department="Physics",
                        level="200")               -> 200 level Physics students

    The pattern below - start with everything, then narrow once per active
    filter - scales cleanly: adding a fourth filter is three more lines, not a
    rewrite of a giant if/elif chain.

    Note the .lower() calls: comparing in a single case means a tutor can type
    'physics' and still match the stored 'Physics'. This is called a
    case-insensitive comparison.
    """
    results = list_students()

    if department:
        wanted = clean_text(department).lower()
        results = [s for s in results if s["department"].lower() == wanted]

    if level:
        wanted = clean_text(level).replace("L", "").replace("l", "")
        results = [s for s in results if s["level"] == wanted]

    if name_contains:
        fragment = clean_text(name_contains).lower()
        results = [s for s in results if fragment in s["name"].lower()]

    log.info("Filtered students (department=%s, level=%s, name~%s) -> %d match(es).",
             department, level, name_contains, len(results))
    return results


# ---------------------------------------------------------------------------
# Update
# ---------------------------------------------------------------------------
def update_student(student_id, changes: dict) -> dict:
    """Change some fields of an existing student, preserving the rest.

    The brief is explicit here: "The update must not wipe the record and
    recreate it blindly." So we follow a read-modify-write cycle:

        existing  = {"student_id": "ST001", "name": "Amina Yusuf",
                     "department": "Computer Science", "level": "200"}
        changes   = {"level": "300"}
        result    = {"student_id": "ST001", "name": "Amina Yusuf",
                     "department": "Computer Science", "level": "300"}
                     ^ untouched fields survive because we start from a COPY of
                       the existing record and only overwrite what changed.

    `dict(student)` makes that copy. Editing the original dictionary directly
    would change the in-memory record even if validation later failed - so an
    invalid update could leave the data half-modified. Working on a copy and
    only committing it at the end avoids that entirely.
    """
    students = json_store.load_students()
    clean_id = validate_student_id(student_id)

    if clean_id not in students:
        log.warning("Update failed: no student with ID %s.", clean_id)
        raise NotFoundError(f"No student found with ID {clean_id}.")

    # Drop fields the user left blank - "I pressed Enter" means "keep it as is".
    requested = {field: value for field, value in changes.items() if clean_text(value)}

    if not requested:
        raise ValidationError("No changes were supplied, so nothing was updated.")

    # Refuse unknown or protected fields instead of quietly ignoring them.
    for field in requested:
        if field not in EDITABLE_FIELDS:
            allowed = ", ".join(EDITABLE_FIELDS)
            raise ValidationError(
                f"'{field}' cannot be updated. Editable fields are: {allowed}."
            )

    # student_id is the dictionary KEY as well as a field. Changing it would
    # mean moving the record to a new key AND relocating every score attached
    # to the old ID - a rename operation, not an update. We keep the two
    # concepts separate and simply forbid it here (the KISS principle).

    updated = dict(students[clean_id])          # <-- the protective copy

    # A lookup table of field name -> the function that validates it. This
    # replaces an if/elif chain and means adding a new editable field later is
    # a one-line change rather than a new branch here.
    validators = {
        "name": validate_name,
        "department": validate_department,
        "level": validate_level,
    }

    applied = {}
    for field, new_value in requested.items():
        clean_value = validators[field](new_value)   # may raise ValidationError
        if clean_value != updated[field]:
            applied[field] = (updated[field], clean_value)
            updated[field] = clean_value

    if not applied:
        raise ValidationError("The values supplied are identical to the current record.")

    students[clean_id] = updated
    json_store.save_students(students)

    summary = ", ".join(
        f"{field}: '{old}' -> '{new}'" for field, (old, new) in applied.items()
    )
    log.info("Updated student %s (%s).", clean_id, summary)
    return updated


def student_exists(student_id) -> bool:
    """Convenience check used by score_service before saving a score."""
    return find_student(student_id) is not None
