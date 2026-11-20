"""Reading, searching and SUMMARISING the data that is already stored.

This module is the "retrieval" half of the reporting layer. It never writes to
disk and never asks the user a question - it takes stored data and turns it
into answers: filtered listings, averages, rankings, top performers.

WHERE THIS ENDS AND analytics_service BEGINS
--------------------------------------------
Once we added grade bands, pass rates, standard deviations and at-risk
detection, this file was heading for 900 lines and two unrelated jobs. So the
work was split:

    report_service.py    -> finding and listing records; simple aggregations
                            (search, filter, average, ranking, top student)
    analytics_service.py -> statistical analysis and the derived academic
                            measures (grades, pass rates, difficulty,
                            at-risk students, cohort standing)

Both read through the same services beneath them, so there is no duplicated
data access. The split is about *reasons to change*: a new filter is a change
to this file, a new academic metric is a change to that one.

TWO KINDS OF FUNCTION LIVE HERE, AND THE SPLIT IS INTENTIONAL

    compute-style  -> returns raw Python data (numbers, lists, dicts)
    format_*       -> returns a printable string built from that data

Why bother? Because a number is reusable and a string is not. `subject_average`
returning 72.4 can be fed into a ranking, a chart, or a CSV export tomorrow. If
it returned "The average is 72.4" it could only ever be printed. Keeping the
calculation separate from the presentation is one of the most useful habits in
software design.
"""

from __future__ import annotations

from services import ValidationError, clean_text
from services import score_service, student_service
from utils import statistics
from utils.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Small shared helpers
# ---------------------------------------------------------------------------
def _format_number(value) -> str:
    """Turn a number (or None) into something safe to print.

    `None` means "no data", so it prints as a dash rather than as 0.00 - see
    utils/statistics.py for why that distinction matters so much.
    """
    return "-" if value is None else f"{value:.2f}"


def render_table(headers: list, rows: list[list]) -> str:
    """Render rows as an aligned plain-text table.

    HOW THE ALIGNMENT WORKS
    1. Convert everything to strings.
    2. For each column, find the width of its longest cell (including header).
    3. Pad every cell to that width with str.ljust().

    Written once here and reused by every format_* function in both reporting
    modules - the DRY principle in action. Without it, each report would
    hand-roll its own spacing and they would all look slightly different.
    """
    if not rows:
        return "   (no records matched)"

    text_rows = [[str(cell) for cell in row] for row in rows]
    widths = [
        max(len(str(headers[i])), max(len(row[i]) for row in text_rows))
        for i in range(len(headers))
    ]

    def render(cells) -> str:
        return "   " + " | ".join(
            str(cell).ljust(widths[i]) for i, cell in enumerate(cells)
        )

    separator = "   " + "-+-".join("-" * width for width in widths)
    lines = [render(headers), separator]
    lines.extend(render(row) for row in text_rows)
    return "\n".join(lines)


def _scores_for_subject(entries: list[dict], subject: str) -> list:
    """Pull the score numbers for one subject out of a student's entry list."""
    return [entry["score"] for entry in entries if entry["subject"] == subject]


# ---------------------------------------------------------------------------
# Retrieval and search
# ---------------------------------------------------------------------------
def search_students(term) -> list[dict]:
    """Find students whose ID, name or department contains `term`.

    This is a broad, forgiving search - the kind you want when a tutor half
    remembers a name. Compare it with student_service.filter_students(), which
    is a precise, field-by-field match. Search casts a wide net; filter narrows
    a known field. Both are useful, and each lives with the right owner:
    filtering by profile field belongs to student_service, so we reuse it
    rather than rewriting it here.
    """
    needle = clean_text(term).lower()
    if not needle:
        raise ValidationError("Please enter something to search for.")

    matches = [
        student for student in student_service.list_students()
        if needle in student["student_id"].lower()
        or needle in student["name"].lower()
        or needle in student["department"].lower()
    ]
    log.info("Search for '%s' returned %d match(es).", needle, len(matches))
    return matches


def filter_scores(subject=None, min_score=None, max_score=None,
                  department=None, level=None) -> list[dict]:
    """Return individual score records matching the given conditions.

    This one joins the two files together. scores.json only knows a student ID,
    so to filter by *department* we must look the student up in students.json
    and copy their profile fields onto each score row. Building a lookup
    dictionary first (`students_by_id`) means each score costs one instant dict
    lookup instead of a fresh scan through every student.

    Returns rows shaped like:
        {"student_id", "name", "department", "level", "subject", "score"}

    This function is the single place where the students-and-scores join
    happens, and several other reports are built on top of it rather than
    repeating the awkward part.
    """
    students_by_id = {s["student_id"]: s for s in student_service.list_students()}
    all_scores = score_service.get_all_scores()

    wanted_subject = clean_text(subject).title() if subject else None
    wanted_department = clean_text(department).lower() if department else None
    wanted_level = clean_text(level) if level else None

    # Validate the numeric bounds up front so a typo is reported clearly rather
    # than crashing in the middle of the loop.
    def _bound(value, label):
        if value is None or clean_text(value) == "":
            return None
        try:
            return float(clean_text(value))
        except ValueError:
            raise ValidationError(
                f"{label} must be a number (you entered '{value}')."
            ) from None

    low = _bound(min_score, "Minimum score")
    high = _bound(max_score, "Maximum score")
    if low is not None and high is not None and low > high:
        raise ValidationError(
            f"Minimum score ({low}) cannot be greater than maximum ({high})."
        )

    results = []
    for student_id, entries in all_scores.items():
        student = students_by_id.get(student_id)
        if student is None:
            # A score whose student was never registered. Should not happen
            # because we validate on the way in, but data can be hand-edited.
            log.warning("scores.json holds entries for unknown student %s.", student_id)
            continue

        if wanted_department and student["department"].lower() != wanted_department:
            continue
        if wanted_level and student["level"] != wanted_level:
            continue

        for entry in entries:
            if wanted_subject and entry["subject"] != wanted_subject:
                continue
            if low is not None and entry["score"] < low:
                continue
            if high is not None and entry["score"] > high:
                continue

            results.append({
                "student_id": student_id,
                "name": student["name"],
                "department": student["department"],
                "level": student["level"],
                "subject": entry["subject"],
                "score": entry["score"],
            })

    results.sort(key=lambda row: (-row["score"], row["name"]))
    log.info("Score filter (subject=%s, %s-%s, dept=%s, level=%s) -> %d row(s).",
             subject, min_score, max_score, department, level, len(results))
    return results


def list_subjects() -> list[str]:
    """Every distinct subject that has at least one recorded score.

    A `set` is used because it stores each value only once, which is exactly
    what "distinct" means - no manual `if subject not in seen` bookkeeping.
    We sort it at the end because sets have no reliable order.
    """
    subjects = {
        entry["subject"]
        for entries in score_service.get_all_scores().values()
        for entry in entries
    }
    return sorted(subjects)


def all_score_values() -> list:
    """Every score in the database as one flat list of numbers.

    Used wherever a whole-school figure is needed. The two stacked `for`
    clauses are a nested comprehension - read them exactly like nested loops.
    """
    return [
        entry["score"]
        for entries in score_service.get_all_scores().values()
        for entry in entries
    ]


# ---------------------------------------------------------------------------
# Aggregations
# ---------------------------------------------------------------------------
def student_average(student_id) -> float | None:
    """The mean of every score a student has, or None if they have none."""
    entries = score_service.get_scores(student_id)
    return statistics.mean([entry["score"] for entry in entries])


def subject_average(subject) -> dict:
    """Class statistics for one subject across every student.

    Returns {"subject", "average", "count", "highest", "lowest"} so one pass
    over the data answers several questions at once. For the fuller picture
    (median, standard deviation, quartiles, pass rate, grade spread) see
    analytics_service.subject_statistics().
    """
    wanted = clean_text(subject).title()
    if not wanted:
        raise ValidationError("Please enter a subject name.")

    values = [
        entry["score"]
        for entries in score_service.get_all_scores().values()
        for entry in entries
        if entry["subject"] == wanted
    ]

    log.info("Computed subject average for '%s' over %d score(s).", wanted, len(values))
    return {
        "subject": wanted,
        "average": statistics.mean(values),
        "count": len(values),
        "highest": max(values) if values else None,
        "lowest": min(values) if values else None,
    }


def top_student_in_subject(subject, department=None, level=None) -> dict | None:
    """The single best performer in a subject, optionally within a filter.

    Returns a row dict, or None when nobody matches.

    We reuse filter_scores() instead of writing a second loop over the data.
    That reuse is deliberate: the awkward students-plus-scores join lives in
    exactly one place, so a fix there fixes every report at once.
    """
    rows = filter_scores(subject=subject, department=department, level=level)
    if not rows:
        return None

    # max() with a `key` returns the item with the largest key value - here the
    # score - rather than sorting the whole list. It is the clearest way to
    # express "the biggest one" in Python.
    best = max(rows, key=lambda row: row["score"])
    log.info("Top student in %s: %s (%s).", subject, best["name"], best["score"])
    return best


def rank_students(department=None, level=None, subject=None, limit=None) -> list[dict]:
    """Rank students by average score, best first.

    * With `subject`, students are ranked on that subject only.
    * Without it, they are ranked on the average of everything they have taken.
    * `department` / `level` narrow the field first.
    * Students with no qualifying scores are excluded - you cannot rank someone
      who has not been assessed.

    THE SORT
        rows.sort(key=lambda row: (-row["average"], row["name"]))

    The key returns a TUPLE, and Python compares tuples left to right: it sorts
    by the first element, and only uses the second to break ties. The minus
    sign flips the average into descending order (highest first) while the name
    stays ascending, so equal averages come out alphabetically. That gives a
    stable, predictable ranking instead of an arbitrary order.
    """
    students = student_service.filter_students(department=department, level=level)
    all_scores = score_service.get_all_scores()
    wanted_subject = clean_text(subject).title() if subject else None

    rows = []
    for student in students:
        entries = all_scores.get(student["student_id"], [])
        values = (
            _scores_for_subject(entries, wanted_subject) if wanted_subject
            else [entry["score"] for entry in entries]
        )
        average = statistics.mean(values)
        if average is None:
            continue

        rows.append({
            "student_id": student["student_id"],
            "name": student["name"],
            "department": student["department"],
            "level": student["level"],
            "average": average,
            "subjects_counted": len(values),
        })

    rows.sort(key=lambda row: (-row["average"], row["name"]))

    # Attach the position AFTER sorting, so rank 1 really is the top row.
    for position, row in enumerate(rows, start=1):
        row["rank"] = position

    if limit:
        rows = rows[:int(limit)]

    log.info("Ranked %d student(s) (department=%s, level=%s, subject=%s).",
             len(rows), department, level, subject)
    return rows


def student_report_card(student_id) -> dict:
    """Everything about one student in a single dictionary: profile + scores.

    get_student() raises NotFoundError if the ID is unknown, so by the time the
    next line runs we know the student is real. Letting the exception do that
    work keeps this function free of defensive if-statements.
    """
    student = student_service.get_student(student_id)
    entries = score_service.get_scores(student["student_id"])
    values = [entry["score"] for entry in entries]

    return {
        "student": student,
        "scores": sorted(entries, key=lambda entry: entry["subject"]),
        "average": statistics.mean(values),
        "best": max(entries, key=lambda entry: entry["score"]) if entries else None,
        "weakest": min(entries, key=lambda entry: entry["score"]) if entries else None,
        "subject_count": len(entries),
    }


def overall_summary() -> dict:
    """A one-glance health check of the whole database."""
    students = student_service.list_students()
    all_scores = score_service.get_all_scores()
    every_score = all_score_values()

    # Counting into a dictionary is a job utils.statistics.frequency() already
    # does, so we reuse it rather than writing the same loop twice.
    by_department = statistics.frequency([s["department"] for s in students])
    by_level = statistics.frequency([s["level"] for s in students])

    students_with_scores = sum(1 for s in students if all_scores.get(s["student_id"]))

    log.info("Generated overall summary (%d students, %d scores).",
             len(students), len(every_score))
    return {
        "total_students": len(students),
        "total_scores": len(every_score),
        "students_with_scores": students_with_scores,
        "students_without_scores": len(students) - students_with_scores,
        "subjects": list_subjects(),
        "statistics": statistics.summarize(every_score),
        "by_department": dict(sorted(by_department.items())),
        "by_level": dict(sorted(by_level.items())),
    }


# ---------------------------------------------------------------------------
# Formatting - turning the data above into text the CLI can print
# ---------------------------------------------------------------------------
def format_students(students: list[dict], title: str = "Students") -> str:
    """Render a list of student profiles, with each one's average, as a table.

    NOTE THE SINGLE READ.
    The obvious way to write this is to call student_average(...) inside the
    loop. But student_average() re-reads scores.json every time, so listing 50
    students would open and parse the same file 50 times. That is the classic
    "N+1 reads" mistake.

    Instead we load the scores ONCE, then look each student up in memory. One
    file read serves the whole table, no matter how many students there are.
    """
    all_scores = score_service.get_all_scores()

    rows = []
    for student in students:
        entries = all_scores.get(student["student_id"], [])
        average = statistics.mean([entry["score"] for entry in entries])
        rows.append([
            student["student_id"], student["name"],
            student["department"], student["level"],
            _format_number(average),
        ])

    header = f"\n{title} ({len(students)} found)\n"
    return header + render_table(["ID", "NAME", "DEPARTMENT", "LEVEL", "AVERAGE"], rows)


def format_score_rows(rows: list[dict], title: str = "Scores") -> str:
    """Render individual score records as a table."""
    table = render_table(
        ["ID", "NAME", "DEPARTMENT", "LEVEL", "SUBJECT", "SCORE"],
        [[r["student_id"], r["name"], r["department"], r["level"],
          r["subject"], r["score"]] for r in rows],
    )
    return f"\n{title} ({len(rows)} found)\n" + table


def format_ranking(rows: list[dict], title: str = "Ranking") -> str:
    """Render a ranking table."""
    table = render_table(
        ["RANK", "ID", "NAME", "DEPARTMENT", "LEVEL", "AVERAGE", "SUBJECTS"],
        [[r["rank"], r["student_id"], r["name"], r["department"], r["level"],
          f"{r['average']:.2f}", r["subjects_counted"]] for r in rows],
    )
    return f"\n{title} ({len(rows)} ranked)\n" + table


def format_subject_average(stats: dict) -> str:
    """Render the result of subject_average()."""
    if stats["count"] == 0:
        return f"\nNo scores have been recorded for '{stats['subject']}' yet."
    return (
        f"\nSubject report: {stats['subject']}\n"
        f"   Scores recorded : {stats['count']}\n"
        f"   Class average   : {_format_number(stats['average'])}\n"
        f"   Highest score   : {stats['highest']}\n"
        f"   Lowest score    : {stats['lowest']}"
    )


def format_report_card(card: dict) -> str:
    """Render the result of student_report_card()."""
    student = card["student"]
    lines = [
        f"\nReport card: {student['name']} ({student['student_id']})",
        f"   Department : {student['department']}",
        f"   Level      : {student['level']}",
        f"   Subjects   : {card['subject_count']}",
        f"   Average    : {_format_number(card['average'])}",
    ]

    if card["best"]:
        lines.append(f"   Best       : {card['best']['subject']} ({card['best']['score']})")
        lines.append(f"   Weakest    : {card['weakest']['subject']} ({card['weakest']['score']})")
        lines.append("")
        lines.append(render_table(["SUBJECT", "SCORE"],
                            [[e["subject"], e["score"]] for e in card["scores"]]))
    else:
        lines.append("   (no scores recorded for this student yet)")

    return "\n".join(lines)


def format_overall_summary(summary: dict) -> str:
    """Render the result of overall_summary()."""
    stats = summary["statistics"]

    departments = "\n".join(
        f"      {name:<24} {count}" for name, count in summary["by_department"].items()
    ) or "      (none)"
    levels = "\n".join(
        f"      Level {name:<18} {count}" for name, count in summary["by_level"].items()
    ) or "      (none)"

    return (
        "\nOverall summary\n"
        f"   Students registered   : {summary['total_students']}\n"
        f"   Scores recorded       : {summary['total_scores']}\n"
        f"   Students with scores  : {summary['students_with_scores']}\n"
        f"   Students without      : {summary['students_without_scores']}\n"
        f"   Mean score            : {_format_number(stats['mean'])}\n"
        f"   Median score          : {_format_number(stats['median'])}\n"
        f"   Standard deviation    : {_format_number(stats['stdev'])}\n"
        f"   Lowest / highest      : {stats['minimum']} / {stats['maximum']}\n"
        f"   Subjects on record    : {', '.join(summary['subjects']) or '(none)'}\n"
        "\n   Students by department:\n" + departments +
        "\n\n   Students by level:\n" + levels
    )


def format_import_summary(summary: dict) -> str:
    """Render the result of score_service.import_scores_from_csv()."""
    lines = [
        f"\nImport finished: {summary['file']}",
        f"   Rows read     : {summary['total']}",
        f"   Imported      : {summary['imported']}",
        f"   Rejected      : {summary['rejected']}",
    ]
    if summary["errors"]:
        lines.append("\n   Rejected rows:")
        lines.extend(f"      - {message}" for message in summary["errors"])
    return "\n".join(lines)
