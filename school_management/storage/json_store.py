"""The persistence layer: the ONLY module allowed to read/write the JSON files.

WHY THIS MODULE EXISTS
----------------------
Imagine if student_service, score_service and report_service each opened
students.json themselves. You would have the same `open()/json.load()` code in
three places, three chances to forget error handling, and if you ever changed
the file format you would have to hunt down every one of them.

Instead we funnel ALL disk access through this one module. The rest of the app
just says "give me the students" and never learns that JSON, files, or even a
disk exist. That is called the *single responsibility principle*: this file has
exactly one job - persistence.

WHAT THIS MODULE DELIBERATELY DOES NOT DO
-----------------------------------------
No menus, no prompts, no validation of business rules, no averages. Those
belong to the services. If you ever feel tempted to add `input()` here, that is
a sign the logic belongs somewhere else.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from utils.logger import get_logger

log = get_logger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent   # .../school_management
DEFAULT_DATA_DIR = BASE_DIR / "data"

# The environment variable that can redirect the data folder.
DATA_DIR_ENV_VAR = "SCHOOL_DATA_DIR"

# Set by set_data_dir(). None means "nobody has overridden it".
_data_dir_override: Path | None = None


# ---------------------------------------------------------------------------
# WHERE DOES THE DATA LIVE?   (a deliberate design seam)
#
# The simplest version of this module hard-wired the paths at import time:
#
#     STUDENTS_FILE = BASE_DIR / "data" / "students.json"
#
# That works fine until you want automated tests. A test that registers a
# student would write into the REAL students.json and destroy the demonstration
# data we submit. The only way round it is for the test to reach in and
# reassign `json_store.STUDENTS_FILE` - poking at another module's internals,
# which breaks silently the moment you rename anything.
#
# The fix is to resolve the location when it is NEEDED rather than when the
# module loads, and to offer two honest ways to change it:
#
#   1. set_data_dir(path)      - used by the tests and by main.py's --data-dir
#   2. SCHOOL_DATA_DIR=...     - an environment variable, so you can run the
#                                app against a different dataset without
#                                editing any code
#
# This is called making a dependency *injectable*, and it is the difference
# between code that can be tested and code that cannot. Note that nothing else
# in the project changed: every other module still just calls load_students().
# ---------------------------------------------------------------------------
def set_data_dir(path) -> None:
    """Point the storage layer at a different folder."""
    global _data_dir_override
    _data_dir_override = Path(path)
    log.info("Data directory set to %s", _data_dir_override)


def reset_data_dir() -> None:
    """Forget any override and go back to the default location."""
    global _data_dir_override
    _data_dir_override = None


def data_dir() -> Path:
    """The folder currently in use, checked in priority order.

    An explicit call beats an environment variable, which beats the built-in
    default. That ordering is the usual convention: the more deliberate and
    specific the instruction, the higher its priority.
    """
    if _data_dir_override is not None:
        return _data_dir_override

    from_environment = os.environ.get(DATA_DIR_ENV_VAR)
    if from_environment:
        return Path(from_environment)

    return DEFAULT_DATA_DIR


def students_file() -> Path:
    """Full path to students.json inside the folder currently in use."""
    return data_dir() / "students.json"


def scores_file() -> Path:
    """Full path to scores.json inside the folder currently in use."""
    return data_dir() / "scores.json"


# ---------------------------------------------------------------------------
# Generic private helpers
#
# The leading underscore in `_read_json` is a Python convention meaning
# "internal - not part of this module's public interface". Nothing enforces it,
# but it tells other developers: import load_students(), not _read_json().
# ---------------------------------------------------------------------------
def _read_json(path: Path) -> dict:
    """Read one JSON file and return a dictionary.

    Three situations are handled:
      1. File does not exist    -> create it with `{}` and return `{}`.
      2. File exists but is not valid JSON -> move it aside, start clean.
      3. File is fine           -> return its contents.

    Case 2 is important. If we returned `{}` silently and the app then saved,
    we would *overwrite* a file that might have been recoverable. Renaming it
    to `.corrupt` keeps the evidence so a human can repair it.
    """
    # `parents=True` creates the data folder too if it is missing.
    # `exist_ok=True` means "do not raise an error if it is already there".
    path.parent.mkdir(parents=True, exist_ok=True)

    if not path.exists():
        log.info("Data file %s not found - creating an empty one.", path.name)
        _write_json(path, {})
        return {}

    try:
        # A `with` block guarantees the file is closed even if an error happens
        # halfway through reading. Always prefer it over a bare open().
        with open(path, "r", encoding="utf-8") as file_handle:
            data = json.load(file_handle)
    except json.JSONDecodeError as error:
        backup = path.with_suffix(path.suffix + ".corrupt")
        os.replace(path, backup)
        log.critical(
            "%s contained invalid JSON (%s). Moved it to %s and started a fresh file.",
            path.name, error, backup.name,
        )
        _write_json(path, {})
        return {}
    except OSError as error:
        # Permissions problems, disk errors, etc. We cannot continue safely.
        log.critical("Could not read %s: %s", path.name, error)
        raise

    # Our whole design assumes the top level of each file is a JSON object
    # (a Python dict). If somebody hand-edited it into a list, say so loudly
    # rather than letting a confusing TypeError surface much later.
    if not isinstance(data, dict):
        log.error("%s should hold a JSON object at the top level - got %s.",
                  path.name, type(data).__name__)
        raise ValueError(
            f"{path.name} is not structured as expected (expected a JSON object)."
        )

    return data


def _write_json(path: Path, data: dict) -> None:
    """Write a dictionary to disk as JSON, safely.

    THE PROBLEM WITH A NORMAL WRITE
    Opening a file in "w" mode empties it immediately. If the program crashes
    (or the power dies) halfway through writing, the original data is gone and
    the new data is incomplete. You lose everything.

    THE FIX: an "atomic write".
      1. Write the new content to a temporary file next to the real one.
      2. Rename the temporary file over the real one.

    `os.replace()` is atomic at the operating-system level: at any instant the
    real filename points either at the complete OLD file or the complete NEW
    file, never at a half-written mess.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")

    try:
        with open(temp_path, "w", encoding="utf-8") as file_handle:
            # indent=2           -> human-readable, so you can open and read it
            # ensure_ascii=False -> keep real characters (é, ñ) instead of escapes
            json.dump(data, file_handle, indent=2, ensure_ascii=False)
        os.replace(temp_path, path)
    except OSError as error:
        log.critical("Could not write %s: %s", path.name, error)
        # Do not leave a stray .tmp file behind on failure.
        if temp_path.exists():
            temp_path.unlink()
        raise


# ---------------------------------------------------------------------------
# The public interface - four tiny, obvious functions.
#
# These wrappers exist so no other module ever has to know the file paths.
# If the school later moves the data folder, this is the only file that changes.
# ---------------------------------------------------------------------------
def load_students() -> dict:
    """Return the whole student database: {student_id: {profile fields...}}."""
    return _read_json(students_file())


def save_students(students: dict) -> None:
    """Overwrite students.json with the given dictionary."""
    _write_json(students_file(), students)
    log.info("students.json saved (%d student record(s)).", len(students))


def load_scores() -> dict:
    """Return the whole score database: {student_id: [ {subject, score}, ... ]}."""
    return _read_json(scores_file())


def save_scores(scores: dict) -> None:
    """Overwrite scores.json with the given dictionary."""
    _write_json(scores_file(), scores)
    total = sum(len(entries) for entries in scores.values())
    log.info("scores.json saved (%d score record(s) across %d student(s)).",
             total, len(scores))
