"""The entry point: the menu loop and nothing else.

Run it with:      python3 main.py        (from inside the school_management folder)
Options:          python3 main.py --help

WHAT THIS FILE IS ALLOWED TO DO
    * draw the menu
    * read what the user types
    * hand those values to the right service function
    * print whatever comes back
    * keep looping until the user chooses to exit

WHAT THIS FILE MUST NEVER DO
    * validate a score
    * open students.json
    * calculate an average

Every one of those already has an owner elsewhere. The brief is firm about
this: "main.py should not carry the full business logic". The practical test is
that you should be able to delete this file, write a web interface instead, and
change nothing in services/, storage/ or utils/.

THE ERROR-HANDLING STRATEGY
Look at the action functions below: there is no error checking inside them at
all. Instead the single try/except in run() catches every SchoolError the
services raise and prints it. That is the payoff of the exception design in
services/__init__.py - one place to handle problems, rather than an
`if not ok:` after every call.
"""

from __future__ import annotations

import argparse
import sys

from services import SchoolError, clean_text
from services import analytics_service, report_service, score_service, student_service
from storage import json_store
from utils.logger import get_logger

# Every module uses get_logger(__name__). In this one file the log lines come
# out tagged "__main__" rather than "main", because Python always names the
# file you launch directly "__main__". That is not a bug - it is the same rule
# the `if __name__ == "__main__":` check at the bottom of this file relies on.
log = get_logger(__name__)

APP_TITLE = "SCHOOL MANAGEMENT SYSTEM"
APP_VERSION = "2.0"

MENU = """
==================================================
              SCHOOL MANAGEMENT SYSTEM
==================================================
  1. Register a new student
  2. Update a student record
  3. Record a score manually
  4. Import scores from a CSV file
  5. List all students
  6. Search students
  7. Filter students (department / level)
  8. View a student report card
  9. Reports and analysis
  0. Exit
=================================================="""

REPORTS_MENU = """
--------------------------------------------------
               REPORTS AND ANALYSIS
--------------------------------------------------
  Finding and listing
    1. Subject average (quick)
    2. Filter scores (subject / score range)
    3. Top student in a subject
    4. Rank students by average

  Statistical analysis
    5. Full subject statistics
    6. Subject difficulty ranking
    7. Performance by department
    8. Performance by level
    9. Whole-school grade distribution

  Student insight
   10. At-risk students
   11. Student standing vs cohort
   12. Overall summary

    0. Back to the main menu
--------------------------------------------------"""


# ---------------------------------------------------------------------------
# Input helpers
#
# Wrapping input() serves two purposes.
#
# 1. It handles EOFError. That happens when there is no more input - for
#    example when the program is fed a file of answers, or the user presses
#    Ctrl+D. Without this, the app would crash with a traceback at the end of
#    an automated run. We treat "no more input" as "the user wants to leave".
#
# 2. It gives every prompt the same look and the same whitespace cleaning, so
#    the 30-odd prompts below stay one line each.
# ---------------------------------------------------------------------------
def ask(prompt: str) -> str:
    """Ask a question and return the cleaned answer (may be empty)."""
    try:
        return clean_text(input(f"{prompt}: "))
    except EOFError:
        print("\nInput stream ended. Goodbye.")
        log.info("Session ended: input stream closed.")
        sys.exit(0)


def ask_optional(prompt: str) -> str:
    """Ask a question the user may skip by pressing Enter."""
    return ask(f"{prompt} (press Enter to skip)")


def pause() -> None:
    """Wait for Enter so results stay on screen before the menu redraws."""
    try:
        input("\nPress Enter to continue...")
    except EOFError:
        pass


# ---------------------------------------------------------------------------
# One function per menu action.
#
# Each is short and does the same three things: gather input, call ONE service
# function, print the result. When an action needs more than about ten lines,
# that is the signal that logic has leaked out of the services and back into
# the CLI - exactly what we are trying to avoid.
# ---------------------------------------------------------------------------
def action_register_student() -> None:
    print("\n--- Register a new student ---")
    student = student_service.register_student(
        student_id=ask("Student ID (e.g. ST001)"),
        name=ask("Full name"),
        department=ask("Department"),
        level=ask(f"Level ({'/'.join(student_service.VALID_LEVELS)})"),
    )
    print(f"\nRegistered {student['name']} ({student['student_id']}) successfully.")


def action_update_student() -> None:
    print("\n--- Update a student record ---")
    student_id = ask("Student ID of the student to update")

    # Show the current record first. get_student() raises NotFoundError if the
    # ID is unknown, and run() catches it - so there is no "if not found" here.
    current = student_service.get_student(student_id)
    print(f"\nCurrent record: {current['name']} | {current['department']} "
          f"| level {current['level']}")
    print("Leave a field blank to keep its current value.")

    updated = student_service.update_student(student_id, {
        "name": ask_optional("New full name"),
        "department": ask_optional("New department"),
        "level": ask_optional("New level"),
    })
    print(f"\nUpdated: {updated['name']} | {updated['department']} "
          f"| level {updated['level']}")


def action_record_score() -> None:
    print("\n--- Record a score manually ---")
    student_id = ask("Student ID")
    entry = score_service.record_score(
        student_id=student_id,
        subject=ask("Subject"),
        score=ask(f"Score ({score_service.MIN_SCORE}-{score_service.MAX_SCORE})"),
    )
    print(f"\nSaved: {entry['subject']} = {entry['score']} for {student_id.upper()}.")


def action_import_csv() -> None:
    print("\n--- Import scores from a CSV file ---")
    print("The file needs the columns: student_id, subject, score")
    print("Example path: data/sample_scores.csv")

    path = ask("Path to the CSV file")
    summary = score_service.import_scores_from_csv(path)
    print(report_service.format_import_summary(summary))


def action_list_students() -> None:
    students = student_service.list_students()
    print(report_service.format_students(students, title="All registered students"))


def action_search_students() -> None:
    print("\n--- Search students ---")
    term = ask("Search by ID, name or department")
    matches = report_service.search_students(term)
    print(report_service.format_students(matches, title=f"Search results for '{term}'"))


def action_filter_students() -> None:
    print("\n--- Filter students ---")
    department = ask_optional("Department")
    level = ask_optional("Level")

    # `or None` converts the empty string from a skipped prompt into None,
    # which is what filter_students() understands as "do not filter on this".
    matches = student_service.filter_students(
        department=department or None,
        level=level or None,
    )
    label = " and ".join(
        filter(None, [department, f"level {level}" if level else ""])
    ) or "all"
    print(report_service.format_students(matches, title=f"Filtered students ({label})"))


def action_report_card() -> None:
    print("\n--- Student report card ---")
    card = report_service.student_report_card(ask("Student ID"))
    print(report_service.format_report_card(card))


# --- The reports submenu: finding and listing -------------------------------
def action_subject_average() -> None:
    _show_known_subjects()
    stats = report_service.subject_average(ask("Subject"))
    print(report_service.format_subject_average(stats))


def action_filter_scores() -> None:
    print("\n--- Filter scores ---")
    rows = report_service.filter_scores(
        subject=ask_optional("Subject") or None,
        min_score=ask_optional("Minimum score") or None,
        max_score=ask_optional("Maximum score") or None,
        department=ask_optional("Department") or None,
        level=ask_optional("Level") or None,
    )
    print(report_service.format_score_rows(rows, title="Matching scores"))


def action_top_in_subject() -> None:
    _show_known_subjects()
    subject = ask("Subject")
    department = ask_optional("Limit to department")
    level = ask_optional("Limit to level")

    best = report_service.top_student_in_subject(
        subject, department=department or None, level=level or None)

    if best is None:
        print(f"\nNo scores found for '{subject}' with those filters.")
        return
    print(f"\nTop student in {best['subject']}: {best['name']} ({best['student_id']}) "
          f"- {best['score']}\n   {best['department']}, level {best['level']}")


def action_rank_students() -> None:
    print("\n--- Rank students by average ---")
    department = ask_optional("Limit to department")
    level = ask_optional("Limit to level")
    subject = ask_optional("Rank on one subject only")

    rows = report_service.rank_students(
        department=department or None, level=level or None, subject=subject or None)
    heading = f" - {subject.title()}" if subject else " - overall average"
    print(report_service.format_ranking(rows, title=f"Ranking{heading}"))


# --- The reports submenu: statistical analysis ------------------------------
def action_subject_statistics() -> None:
    _show_known_subjects()
    data = analytics_service.subject_statistics(ask("Subject"))
    print(analytics_service.format_subject_statistics(data))


def action_subject_difficulty() -> None:
    rows = analytics_service.subject_difficulty_ranking()
    if not rows:
        print("\nNo scores have been recorded yet, so difficulty cannot be ranked.")
        return
    print(analytics_service.format_difficulty_ranking(rows))


def action_department_performance() -> None:
    rows = analytics_service.department_performance()
    print(analytics_service.format_group_performance(rows, "department"))


def action_level_performance() -> None:
    rows = analytics_service.level_performance()
    print(analytics_service.format_group_performance(rows, "level"))


def action_whole_school_grades() -> None:
    print(analytics_service.format_whole_school_grades(
        analytics_service.whole_school_grades()))


# --- The reports submenu: student insight -----------------------------------
def action_at_risk() -> None:
    print("\n--- At-risk students ---")
    print(f"Defaults: average below {analytics_service.AT_RISK_AVERAGE:g}, "
          f"or {analytics_service.AT_RISK_FAIL_COUNT}+ failed subjects.")

    raw_average = ask_optional("Flag averages below")
    raw_failures = ask_optional("Flag this many failed subjects or more")

    # The thresholds are optional, so fall back to the module defaults when the
    # user just presses Enter. float()/int() are safe here because a bad value
    # raises ValueError, which run()'s broad handler reports.
    average_below = float(raw_average) if raw_average else analytics_service.AT_RISK_AVERAGE
    min_failures = int(raw_failures) if raw_failures else analytics_service.AT_RISK_FAIL_COUNT

    rows = analytics_service.at_risk_students(
        average_below=average_below, min_failures=min_failures)
    print(analytics_service.format_at_risk(rows))


def action_student_standing() -> None:
    print("\n--- Student standing against the cohort ---")
    data = analytics_service.student_standing(ask("Student ID"))
    print(analytics_service.format_student_standing(data))


def action_overall_summary() -> None:
    print(report_service.format_overall_summary(report_service.overall_summary()))


def _show_known_subjects() -> None:
    """Print the subjects already in the data so the user can type one exactly."""
    subjects = report_service.list_subjects()
    print(f"\nSubjects on record: {', '.join(subjects) if subjects else '(none yet)'}")


# ---------------------------------------------------------------------------
# Dispatch tables
#
# Mapping "menu choice" -> "function to run" instead of writing
#     if choice == "1": ...
#     elif choice == "2": ...
# keeps the loops short and means adding a menu item is one dictionary entry
# plus one function. Functions are ordinary values you can store in a dict,
# exactly like numbers or strings. Note there are no parentheses after the
# names - we are storing the function itself, not calling it yet.
# ---------------------------------------------------------------------------
REPORT_ACTIONS = {
    "1": action_subject_average,
    "2": action_filter_scores,
    "3": action_top_in_subject,
    "4": action_rank_students,
    "5": action_subject_statistics,
    "6": action_subject_difficulty,
    "7": action_department_performance,
    "8": action_level_performance,
    "9": action_whole_school_grades,
    "10": action_at_risk,
    "11": action_student_standing,
    "12": action_overall_summary,
}

MENU_ACTIONS = {
    "1": action_register_student,
    "2": action_update_student,
    "3": action_record_score,
    "4": action_import_csv,
    "5": action_list_students,
    "6": action_search_students,
    "7": action_filter_students,
    "8": action_report_card,
    "9": lambda: run_menu(REPORTS_MENU, REPORT_ACTIONS, "Choose a report", "0-12"),
}


def run_menu(menu_text: str, actions: dict, prompt: str, valid_range: str) -> None:
    """Run one menu loop until the user chooses 0.

    THE MAIN MENU AND THE REPORTS SUBMENU ARE THE SAME ALGORITHM:
        show the options -> read a choice -> look it up -> call it -> repeat

    So rather than writing that loop twice, it is written once here and called
    with different menus and dispatch tables. That is the DRY principle applied
    to control flow, and it means a fix to the error handling automatically
    applies to both menus.
    """
    while True:
        print(menu_text)
        choice = ask(prompt)

        if choice == "0":
            return

        action = actions.get(choice)
        if action is None:
            print(f"\nThat is not one of the options. Please choose {valid_range}.")
            continue

        # THE SINGLE POINT OF ERROR HANDLING.
        #
        # Every rule our services enforce arrives here as a SchoolError, and we
        # turn it into one tidy line for the user. The loop then continues, so
        # a mistyped score never ends the session - which is exactly what the
        # brief means by "the program should not terminate after one action".
        try:
            action()
        except SchoolError as error:
            print(f"\n[!] {error}")
        except Exception as error:
            # A genuine bug, not a rule the user broke. We show a short message
            # but write the FULL traceback to the log via exc_info, so the user
            # is not shown a wall of red text yet nothing is lost for
            # debugging. Catching this broadly is what stops one unexpected bug
            # from killing a tutor's whole session.
            print("\n[!] Something went wrong. The details were written to app.log.")
            log.exception("Unexpected error on menu option %s: %s", choice, error)

        pause()


def build_argument_parser() -> argparse.ArgumentParser:
    """Define the command-line options.

    `argparse` is the standard library's tool for this. It gives us --help,
    type checking and error messages for free - writing that by hand from
    sys.argv is a classic beginner trap.

    Why is there no --log-file option? Because logging is configured the
    moment the first module is imported, which happens at the top of this file
    - before any code here could read an argument. Set SCHOOL_LOG_FILE in the
    environment instead, which is read during that import. This is a real
    example of *import-time side effects* constraining a design, and it is
    worth noticing rather than fighting.
    """
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Interactive CLI for managing student records and scores.",
        epilog="Environment variables: SCHOOL_DATA_DIR, SCHOOL_LOG_FILE.",
    )
    parser.add_argument(
        "--data-dir",
        metavar="PATH",
        help="read and write the JSON files in this folder instead of ./data",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_TITLE} {APP_VERSION}",
    )
    return parser


def run(argv: list[str] | None = None) -> None:
    """Parse any options, then start the main menu loop.

    `argv=None` lets argparse read the real command line, while a test can
    pass its own list instead. Accepting the arguments rather than reaching for
    sys.argv directly is what makes this function callable from a test at all.
    """
    options = build_argument_parser().parse_args(argv)

    if options.data_dir:
        json_store.set_data_dir(options.data_dir)
        print(f"Using data folder: {json_store.data_dir()}")

    print(f"\nWelcome to the {APP_TITLE} (version {APP_VERSION}).")
    log.info("Application started (data folder: %s).", json_store.data_dir())

    run_menu(MENU, MENU_ACTIONS, "Choose an option", "0-9")

    print("\nGoodbye.")
    log.info("Application exited normally.")


# ---------------------------------------------------------------------------
# `if __name__ == "__main__"` means "only run this when the file is executed
# directly, not when it is imported by another file". Without it, importing
# main.py (to test a function, say) would launch the whole menu.
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        # The user pressed Ctrl+C. Exit politely instead of dumping a traceback.
        print("\n\nInterrupted. Goodbye.")
        log.info("Application interrupted by the user (Ctrl+C).")
