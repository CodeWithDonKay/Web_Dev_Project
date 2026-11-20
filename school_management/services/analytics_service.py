"""Academic ANALYSIS: grades, pass rates, difficulty, risk and standing.

WHY THIS MODULE EXISTS SEPARATELY FROM report_service
-----------------------------------------------------
report_service answers "find me these records" and "what is the average".
This module answers the harder questions a head of department actually asks:

    Which subject is hurting the students most?
    Which students are about to fail out, and why?
    Is this department genuinely stronger, or just marking more softly?
    Where does this one student really stand against their cohort?

Those are different jobs with different reasons to change, so they live in
different files. A new search filter is a change to report_service; a new
academic measure is a change to this one. That is the single-responsibility
principle applied at the level of the *file* rather than the function.

THE LAYERS UNDERNEATH
---------------------
    analytics_service   <- academic meaning (grades, pass marks, risk)
          |
          +-- utils/statistics.py   <- pure maths (mean, stdev, percentile)
          +-- report_service        <- the students+scores join, table rendering
          +-- student_service / score_service  <- reading records

Notice the division of labour with utils/statistics.py. That module knows how
to compute a standard deviation but has no idea what a pass mark is. This
module knows that 40 is a pass but does not know how to compute a standard
deviation. Neither could do the other's job, and that is exactly why both are
easy to read and easy to test.
"""

from __future__ import annotations

from services import ValidationError, clean_text
from services import report_service, score_service, student_service
from utils import statistics
from utils.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# THE GRADING RULES
#
# All of the academic policy for the whole application sits in these few
# constants. That is deliberate: a school that grades differently changes four
# lines here and every report below follows automatically. If these numbers
# were scattered through the functions as literals, changing the pass mark
# would mean hunting through hundreds of lines and hoping you found them all.
#
# Each band is (letter, minimum score, grade point) on a common
# Nigerian-university 5-point scale.
# ---------------------------------------------------------------------------
GRADE_SCALE = (
    ("A", 70, 5),
    ("B", 60, 4),
    ("C", 50, 3),
    ("D", 45, 2),
    ("E", 40, 1),
    ("F", 0, 0),
)

PASS_MARK = 40              # below this is a fail

# A student is flagged "at risk" if EITHER of these is true. Two independent
# triggers, because they catch different problems: a low overall average
# catches steady under-performance, while a count of failed subjects catches
# the student who is strong in most things but failing two badly enough to be
# held back.
AT_RISK_AVERAGE = 45.0
AT_RISK_FAIL_COUNT = 2


# ---------------------------------------------------------------------------
# Grading a single score
# ---------------------------------------------------------------------------
def grade_for(score) -> str:
    """Return the letter grade for one score.

        grade_for(85)  ->  "A"
        grade_for(59)  ->  "C"
        grade_for(12)  ->  "F"

    HOW THE LOOKUP WORKS
    GRADE_SCALE is ordered from highest band to lowest, so we walk down it and
    return the first band whose minimum the score reaches. Because "F" has a
    minimum of 0, the loop is guaranteed to find a match and the final return
    is only a safety net.

    This replaces the if/elif chain most people write first:

        if score >= 70: return "A"
        elif score >= 60: return "B"
        ...

    The loop version is the same logic, but the *policy* now lives in data
    (GRADE_SCALE) rather than in code - so it can be changed, printed, or
    tested without touching this function at all.
    """
    for letter, minimum, _points in GRADE_SCALE:
        if score >= minimum:
            return letter
    return GRADE_SCALE[-1][0]


def grade_point(score) -> int:
    """Return the grade point (0-5) for one score."""
    for _letter, minimum, points in GRADE_SCALE:
        if score >= minimum:
            return points
    return 0


def is_pass(score) -> bool:
    """True when a score reaches the pass mark."""
    return score >= PASS_MARK


def pass_rate(values: list) -> float | None:
    """The percentage of scores at or above the pass mark.

        pass_rate([80, 60, 30, 20])  ->  50.0

    Returns None for an empty list, consistent with utils/statistics.py: "no
    scores recorded" is not the same fact as "a pass rate of zero", and
    reporting the first as the second would misrepresent a subject nobody has
    sat yet.
    """
    if not values:
        return None
    passed = sum(1 for value in values if is_pass(value))
    return round((passed / len(values)) * 100, 2)


def grade_point_average(values: list) -> float | None:
    """The mean grade point across a list of scores - a GPA on the 5-point scale.

    This is a genuinely different measure from the mean score, and the
    difference is instructive. Scores of 69 and 70 are one mark apart but sit
    in different bands, so they contribute 4 and 5 points. A GPA therefore
    rewards crossing band boundaries rather than raw marks, which is exactly
    how degree classifications actually work.
    """
    if not values:
        return None
    return round(sum(grade_point(value) for value in values) / len(values), 2)


def grade_distribution(values: list) -> dict[str, int]:
    """Count how many scores fall in each letter band.

        grade_distribution([85, 72, 65, 30])  ->  {"A": 2, "B": 1, ..., "F": 1}

    Every band appears even when its count is zero, so a printed chart keeps
    the same rows every time instead of silently dropping the grades nobody
    achieved. We build the zeroed dictionary first, then count into it.
    """
    counts = {letter: 0 for letter, _minimum, _points in GRADE_SCALE}
    for value in values:
        counts[grade_for(value)] += 1
    return counts


# ---------------------------------------------------------------------------
# Subject-level analysis
# ---------------------------------------------------------------------------
def subject_statistics(subject) -> dict:
    """The full statistical picture for one subject.

    Where report_service.subject_average() gives mean/high/low, this adds
    median, standard deviation, quartiles, pass rate, GPA, the grade spread
    and a histogram - everything needed to judge not just how a class did on
    average but how the marks were *distributed*.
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

    log.info("Computed full statistics for subject '%s' (%d score(s)).",
             wanted, len(values))
    return {
        "subject": wanted,
        "statistics": statistics.summarize(values),
        "pass_rate": pass_rate(values),
        "passed": sum(1 for value in values if is_pass(value)),
        "failed": sum(1 for value in values if not is_pass(value)),
        "gpa": grade_point_average(values),
        "grades": grade_distribution(values),
        "histogram": statistics.histogram(values),
    }


def subject_difficulty_ranking() -> list[dict]:
    """Rank every subject from hardest to easiest.

    "Hardest" is defined here as the lowest mean score. That is a judgement
    call worth defending: a low mean could mean a hard paper, weak teaching, or
    a demanding marker - this report cannot tell those apart, and it should not
    pretend to. What it does is point a head of department at the subject worth
    investigating first.

    Pass rate and standard deviation are reported alongside the mean because
    together they tell a much richer story:

        low mean + low stdev   -> the whole class struggled; likely the paper
        low mean + high stdev  -> the class split in two; likely the teaching
                                  or the prerequisites

    Sorted by mean ascending, so the subject needing attention is row 1.
    """
    rows = []
    for subject in report_service.list_subjects():
        values = [
            entry["score"]
            for entries in score_service.get_all_scores().values()
            for entry in entries
            if entry["subject"] == subject
        ]
        rows.append({
            "subject": subject,
            "count": len(values),
            "mean": statistics.mean(values),
            "median": statistics.median(values),
            "stdev": statistics.stdev(values),
            "pass_rate": pass_rate(values),
            "lowest": min(values) if values else None,
            "highest": max(values) if values else None,
        })

    # `or 0` guards against a None mean, which would make the comparison
    # explode. A subject with no scores cannot appear here anyway (it would not
    # be in list_subjects()), but the guard documents the assumption.
    rows.sort(key=lambda row: (row["mean"] or 0, row["subject"]))
    log.info("Ranked %d subject(s) by difficulty.", len(rows))
    return rows


# ---------------------------------------------------------------------------
# Group-level analysis
# ---------------------------------------------------------------------------
def _group_performance(group_field: str) -> list[dict]:
    """Shared engine behind department_performance and level_performance.

    Both reports do exactly the same work, differing only in which profile
    field they group by. Writing it once and passing the field name in is the
    DRY principle: the alternative is two near-identical 30-line functions
    that will inevitably drift apart when one of them gets a bug fix.

    `group_field` must be a key of a student record - "department" or "level".
    """
    students = student_service.list_students()
    all_scores = score_service.get_all_scores()

    # Collect the scores belonging to each group. setdefault() creates the
    # empty list the first time we meet a group name.
    grouped: dict[str, list] = {}
    member_counts: dict[str, int] = {}

    for student in students:
        key = student[group_field]
        member_counts[key] = member_counts.get(key, 0) + 1
        entries = all_scores.get(student["student_id"], [])
        grouped.setdefault(key, []).extend(entry["score"] for entry in entries)

    rows = []
    for key, values in grouped.items():
        rows.append({
            "group": key,
            "students": member_counts[key],
            "scores": len(values),
            "mean": statistics.mean(values),
            "median": statistics.median(values),
            "stdev": statistics.stdev(values),
            "pass_rate": pass_rate(values),
            "gpa": grade_point_average(values),
        })

    # Best first, but push groups with no scores at all to the bottom rather
    # than letting them sort as if they scored zero.
    rows.sort(key=lambda row: (row["mean"] is None, -(row["mean"] or 0), row["group"]))
    return rows


def department_performance() -> list[dict]:
    """Compare departments against each other."""
    rows = _group_performance("department")
    log.info("Computed performance for %d department(s).", len(rows))
    return rows


def level_performance() -> list[dict]:
    """Compare year levels against each other."""
    rows = _group_performance("level")
    log.info("Computed performance for %d level(s).", len(rows))
    return rows


# ---------------------------------------------------------------------------
# Student-level analysis
# ---------------------------------------------------------------------------
def at_risk_students(average_below: float = AT_RISK_AVERAGE,
                     min_failures: int = AT_RISK_FAIL_COUNT) -> list[dict]:
    """Find students in academic trouble, with the reason for each flag.

    Two independent triggers, as described at the top of this file. A student
    is flagged if EITHER applies.

    THE MOST IMPORTANT PART OF THIS FUNCTION IS THE `reasons` LIST.
    A report that just says "ST008 is at risk" is nearly useless - a tutor
    cannot act on it. One that says "average 48.50 is below 45" and "failing 2
    subject(s): Mathematics, Physics" tells them exactly what to do next.
    Making the *reasoning* part of the output, not just the verdict, is what
    turns a number into something a human can use.

    The thresholds are arguments rather than hard-coded constants so a tutor
    can tighten or loosen the net without anybody editing the source.

    Students with no scores are excluded. We have no evidence about them, and
    an absence of data is not evidence of failure - exactly the same principle
    behind returning None instead of 0 in utils/statistics.py.
    """
    all_scores = score_service.get_all_scores()
    rows = []

    for student in student_service.list_students():
        entries = all_scores.get(student["student_id"], [])
        if not entries:
            continue

        values = [entry["score"] for entry in entries]
        average = statistics.mean(values)
        failed = [entry for entry in entries if not is_pass(entry["score"])]

        reasons = []
        if average is not None and average < average_below:
            reasons.append(f"average {average:.2f} is below {average_below:g}")
        if len(failed) >= min_failures:
            subject_list = ", ".join(sorted(entry["subject"] for entry in failed))
            reasons.append(f"failing {len(failed)} subject(s): {subject_list}")

        if not reasons:
            continue

        rows.append({
            "student_id": student["student_id"],
            "name": student["name"],
            "department": student["department"],
            "level": student["level"],
            "average": average,
            "grade": grade_for(average),
            "failed_count": len(failed),
            "subject_count": len(entries),
            "reasons": reasons,
        })

    # Weakest first - this is a worklist, so the most urgent case is row 1.
    rows.sort(key=lambda row: (row["average"], row["name"]))
    log.info("Identified %d at-risk student(s) (average<%s or failures>=%d).",
             len(rows), average_below, min_failures)
    return rows


def student_standing(student_id) -> dict:
    """Where one student sits relative to their cohort, subject by subject.

    This is the richest single report in the application, and the reason it is
    worth building is that a raw average tells a student almost nothing. "You
    averaged 64" means something completely different in a cohort averaging 45
    than in one averaging 80.

    So for the student overall we compute:
      * their mean, median and GPA
      * the cohort mean (every score in the school)
      * their z-score     - how many standard deviations from the cohort mean
      * their percentile  - what fraction of all scores they beat

    And for each individual subject we compare their mark against that
    subject's own cohort, which surfaces something an overall average hides
    completely: a student can be above average overall while sitting well
    below average in the one subject that is about to fail them.

    See utils/statistics.z_score for why this comparison is more meaningful
    than the raw marks.
    """
    student = student_service.get_student(student_id)
    entries = score_service.get_scores(student["student_id"])
    values = [entry["score"] for entry in entries]

    cohort_values = report_service.all_score_values()
    average = statistics.mean(values)

    # Per-subject comparison against everyone who sat that same subject.
    subject_rows = []
    for entry in sorted(entries, key=lambda item: item["subject"]):
        peers = [
            other["score"]
            for other_entries in score_service.get_all_scores().values()
            for other in other_entries
            if other["subject"] == entry["subject"]
        ]
        subject_mean = statistics.mean(peers)
        subject_rows.append({
            "subject": entry["subject"],
            "score": entry["score"],
            "grade": grade_for(entry["score"]),
            "subject_mean": subject_mean,
            # How far above (+) or below (-) that subject's average they are.
            "difference": (round(entry["score"] - subject_mean, 2)
                           if subject_mean is not None else None),
            "percentile": statistics.percentile_rank(peers, entry["score"]),
            "passed": is_pass(entry["score"]),
        })

    log.info("Computed standing for %s (%s).", student["student_id"], student["name"])
    return {
        "student": student,
        "subject_count": len(entries),
        "average": average,
        "median": statistics.median(values),
        "grade": grade_for(average) if average is not None else None,
        "gpa": grade_point_average(values),
        "pass_rate": pass_rate(values),
        "cohort_average": statistics.mean(cohort_values),
        "z_score": (statistics.z_score(average, cohort_values)
                    if average is not None else None),
        "percentile": (statistics.percentile_rank(cohort_values, average)
                       if average is not None else None),
        "grades": grade_distribution(values),
        "subjects": subject_rows,
    }


def whole_school_grades() -> dict:
    """The grade spread and histogram across every score in the database."""
    values = report_service.all_score_values()
    log.info("Computed whole-school grade distribution over %d score(s).", len(values))
    return {
        "count": len(values),
        "statistics": statistics.summarize(values),
        "grades": grade_distribution(values),
        "histogram": statistics.histogram(values),
        "pass_rate": pass_rate(values),
        "gpa": grade_point_average(values),
    }


# ---------------------------------------------------------------------------
# Formatting
#
# These reuse report_service.render_table() rather than carrying a second copy
# of the column-alignment logic. The brief assigns "formatting summary output
# for the CLI" to the reporting layer, and both of these modules are part of
# that layer, so sharing one renderer keeps every table in the app identical.
# ---------------------------------------------------------------------------
def _number(value) -> str:
    """Format a number for display, or a dash when there is no data."""
    return "-" if value is None else f"{value:.2f}"


def format_bar_chart(counts: dict, width: int = 36) -> str:
    """Draw a horizontal bar chart out of plain text characters.

        A |##################################   6
        B |###################                  3

    HOW THE SCALING WORKS
    The longest bar is `width` characters, and every other bar is drawn in
    proportion to it:

        bar_length = (count / biggest) * width

    Scaling to the biggest value rather than to a fixed maximum means the
    chart always fills the available space and stays readable whether the
    counts are in single digits or the hundreds.

    A chart like this costs about ten lines and makes a distribution instantly
    readable in a way a column of numbers never is.
    """
    if not counts or not any(counts.values()):
        return "   (no scores to chart)"

    biggest = max(counts.values())
    lines = []
    for label, count in counts.items():
        bar_length = int((count / biggest) * width) if count else 0
        # A count of 1 should still show something, so never round down to zero.
        if count and bar_length == 0:
            bar_length = 1
        lines.append(f"   {str(label):>7} | {'#' * bar_length:<{width}} {count}")
    return "\n".join(lines)


def format_subject_statistics(data: dict) -> str:
    """Render the result of subject_statistics()."""
    stats = data["statistics"]
    if stats["count"] == 0:
        return f"\nNo scores have been recorded for '{data['subject']}' yet."

    return (
        f"\nFull statistics: {data['subject']}\n"
        f"   Scores recorded     : {stats['count']}\n"
        f"   Mean                : {_number(stats['mean'])}\n"
        f"   Median              : {_number(stats['median'])}\n"
        f"   Standard deviation  : {_number(stats['stdev'])}\n"
        f"   Lowest / highest    : {stats['minimum']} / {stats['maximum']}\n"
        f"   Range               : {_number(stats['range'])}\n"
        f"   Q1 / Q3             : {_number(stats['q1'])} / {_number(stats['q3'])}\n"
        f"   Pass rate           : {_number(data['pass_rate'])}%  "
        f"({data['passed']} passed, {data['failed']} failed)\n"
        f"   Grade point average : {_number(data['gpa'])} / 5.00\n"
        "\n   Grade spread:\n" + format_bar_chart(data["grades"]) +
        "\n\n   Score distribution:\n" + format_bar_chart(data["histogram"])
    )


def format_difficulty_ranking(rows: list[dict]) -> str:
    """Render the result of subject_difficulty_ranking()."""
    table = report_service.render_table(
        ["#", "SUBJECT", "SCORES", "MEAN", "MEDIAN", "STDEV", "PASS %", "LOW", "HIGH"],
        [[index, r["subject"], r["count"], _number(r["mean"]), _number(r["median"]),
          _number(r["stdev"]), _number(r["pass_rate"]), r["lowest"], r["highest"]]
         for index, r in enumerate(rows, start=1)],
    )
    return (
        "\nSubject difficulty (hardest first, by mean score)\n" + table +
        "\n\n   Reading this: a low mean with a LOW standard deviation suggests the"
        "\n   paper was hard for everyone. A low mean with a HIGH standard deviation"
        "\n   suggests the class split - some students coped and others did not."
    )


def format_group_performance(rows: list[dict], label: str) -> str:
    """Render department_performance() or level_performance()."""
    table = report_service.render_table(
        [label.upper(), "STUDENTS", "SCORES", "MEAN", "MEDIAN", "STDEV", "PASS %", "GPA"],
        [[r["group"], r["students"], r["scores"], _number(r["mean"]),
          _number(r["median"]), _number(r["stdev"]), _number(r["pass_rate"]),
          _number(r["gpa"])] for r in rows],
    )
    return f"\nPerformance by {label} (strongest first)\n" + table


def format_at_risk(rows: list[dict]) -> str:
    """Render the result of at_risk_students()."""
    if not rows:
        return (
            f"\nNo students are currently flagged at risk "
            f"(average below {AT_RISK_AVERAGE:g}, or {AT_RISK_FAIL_COUNT}+ failed subjects)."
        )

    lines = [f"\nAt-risk students ({len(rows)} flagged, most urgent first)"]
    lines.append(report_service.render_table(
        ["ID", "NAME", "DEPARTMENT", "LEVEL", "AVERAGE", "GRADE", "FAILED"],
        [[r["student_id"], r["name"], r["department"], r["level"],
          _number(r["average"]), r["grade"], f"{r['failed_count']}/{r['subject_count']}"]
         for r in rows],
    ))

    lines.append("\n   Why each student was flagged:")
    for row in rows:
        lines.append(f"      {row['student_id']} {row['name']}")
        for reason in row["reasons"]:
            lines.append(f"         - {reason}")
    return "\n".join(lines)


def format_student_standing(data: dict) -> str:
    """Render the result of student_standing()."""
    student = data["student"]

    if data["subject_count"] == 0:
        return (f"\n{student['name']} ({student['student_id']}) has no scores "
                "recorded yet, so there is nothing to compare.")

    # A plain-language reading of the z-score, because "z = 1.27" means nothing
    # to most people while "above the school average" means everything.
    z = data["z_score"]
    if z is None:
        verdict = "cannot be compared (not enough spread in the data)"
    elif z >= 1:
        verdict = "well above the school average"
    elif z > 0.1:
        verdict = "slightly above the school average"
    elif z >= -0.1:
        verdict = "right at the school average"
    elif z > -1:
        verdict = "slightly below the school average"
    else:
        verdict = "well below the school average"

    lines = [
        f"\nStanding: {student['name']} ({student['student_id']})",
        f"   Department / level  : {student['department']}, level {student['level']}",
        f"   Subjects taken      : {data['subject_count']}",
        f"   Average / median    : {_number(data['average'])} / {_number(data['median'])}",
        f"   Overall grade       : {data['grade']}",
        f"   Grade point average : {_number(data['gpa'])} / 5.00",
        f"   Personal pass rate  : {_number(data['pass_rate'])}%",
        "",
        f"   School average      : {_number(data['cohort_average'])}",
        f"   Z-score             : {_number(data['z_score'])}  ({verdict})",
        f"   Percentile          : {_number(data['percentile'])}  "
        f"(beats or matches that % of all recorded scores)",
        "",
        "   Subject by subject, against everyone who sat the same subject:",
    ]

    lines.append(report_service.render_table(
        ["SUBJECT", "SCORE", "GRADE", "SUBJ MEAN", "VS MEAN", "PERCENTILE", "RESULT"],
        [[r["subject"], r["score"], r["grade"], _number(r["subject_mean"]),
          # An explicit + sign makes "above average" readable at a glance.
          ("-" if r["difference"] is None else f"{r['difference']:+.2f}"),
          _number(r["percentile"]), "pass" if r["passed"] else "FAIL"]
         for r in data["subjects"]],
    ))
    return "\n".join(lines)


def format_whole_school_grades(data: dict) -> str:
    """Render the result of whole_school_grades()."""
    if data["count"] == 0:
        return "\nNo scores have been recorded yet."

    stats = data["statistics"]
    return (
        "\nWhole-school grade distribution\n"
        f"   Scores recorded     : {data['count']}\n"
        f"   Mean / median       : {_number(stats['mean'])} / {_number(stats['median'])}\n"
        f"   Standard deviation  : {_number(stats['stdev'])}\n"
        f"   Pass rate           : {_number(data['pass_rate'])}%\n"
        f"   Grade point average : {_number(data['gpa'])} / 5.00\n"
        "\n   Grades:\n" + format_bar_chart(data["grades"]) +
        "\n\n   Score ranges:\n" + format_bar_chart(data["histogram"]) +
        "\n\n   Grading scale: " +
        ", ".join(f"{letter} {minimum}+" for letter, minimum, _ in GRADE_SCALE[:-1]) +
        f", F below {PASS_MARK}"
    )
