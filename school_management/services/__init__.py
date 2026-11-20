"""The `services` package: all the business logic of the school system.

WHY THIS FILE EXISTS
--------------------
A file named `__init__.py` turns a plain folder into an importable *package*,
so the rest of the project can write `from services import student_service`.

But it is not just a marker. It is also the natural home for anything the whole
package shares. Here we put two things:

  1. The custom exception types every service raises.
  2. Two tiny text helpers that more than one service needs.

Putting them here means we write them once (the DRY principle) instead of
copying them into student_service.py, score_service.py and report_service.py.


HOW ERRORS TRAVEL THROUGH THIS APP  (an important design decision)
------------------------------------------------------------------
There are two common ways for a function to report a problem:

  (a) Return a flag:   ok, message = register_student(...)
      Every single caller must then remember to check `ok`. Forget once and a
      bug slips through silently.

  (b) Raise an exception:  raise ValidationError("Level must be 100-500")
      The problem cannot be ignored. It travels up automatically until some
      caller decides to handle it.

We use (b). The payoff is visible in main.py: instead of checking a return flag
after every call, it wraps the menu in ONE `except SchoolError` block. Every
service function is then free to just say what is wrong and stop.

The classes below form an *exception hierarchy*:

        Exception
            +-- SchoolError            <- "something our app rejected"
                  +-- ValidationError  <- the input was bad
                  +-- NotFoundError    <- we looked, it is not there
                  +-- DuplicateError   <- it is already there

Because the three specific errors all inherit from SchoolError, a caller can be
as broad or as narrow as it likes:

    except ValidationError:   # only bad input
    except SchoolError:       # any problem our app knows how to describe

That is the whole point of inheritance here: one `except` line catches the
family, and we never accidentally swallow a real bug such as a TypeError.
"""

from __future__ import annotations


class SchoolError(Exception):
    """Base class for every error this application raises on purpose.

    The message of any SchoolError is written to be shown directly to the
    person using the CLI, so keep the wording plain and human.
    """


class ValidationError(SchoolError):
    """Input failed a rule (empty name, score of 250, level of 999...)."""


class NotFoundError(SchoolError):
    """We searched for a record by ID and it does not exist."""


class DuplicateError(SchoolError):
    """Saving this would create a duplicate we do not allow."""


# ---------------------------------------------------------------------------
# Shared text helpers
#
# Both student_service and score_service take raw text typed by a human, and
# humans type "  amina  yusuf " when they mean "Amina Yusuf". Cleaning input
# before validating it is called *normalisation*, and doing it consistently is
# what makes later searching and grouping actually work.
# ---------------------------------------------------------------------------
def clean_text(value) -> str:
    """Turn any raw input into a tidy string.

        clean_text("  amina   yusuf ")  ->  "amina yusuf"
        clean_text(None)                ->  ""

    `str(value).split()` breaks the text on ANY run of whitespace (spaces,
    tabs, newlines) and throws away the empty pieces; `" ".join(...)` puts it
    back together with exactly one space between words. That single line both
    trims the ends and collapses double spaces in the middle.
    """
    if value is None:
        return ""
    return " ".join(str(value).split())


def require_text(value, field_label: str) -> str:
    """Clean a value and refuse to continue if nothing is left.

    This enforces the brief's rule that incomplete records must be rejected.
    Note that it *returns the cleaned value* - so callers get validation and
    normalisation from a single call and cannot forget to use the clean form.
    """
    cleaned = clean_text(value)
    if not cleaned:
        raise ValidationError(f"{field_label} is required and cannot be blank.")
    return cleaned
