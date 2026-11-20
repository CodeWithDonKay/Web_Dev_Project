"""Tests for services/analytics_service.py - grades, risk and standing.

The grade boundary tests below look repetitive, and that is the point.
Off-by-one errors at band edges (is 70 an A or a B?) are the single most
likely bug in any grading system, they are invisible in normal use, and they
matter enormously to the student on the wrong side of the line. So every
boundary is pinned down explicitly.
"""

from __future__ import annotations

import unittest

from services import ValidationError
from services import analytics_service
from storage import json_store
from tests.support import ServiceTestCase


class TestGrading(unittest.TestCase):
    """Pure grading rules - no database needed."""

    def test_every_grade_boundary(self):
        # The pairs below are (score, expected letter), chosen to sit exactly
        # ON each boundary and exactly one mark BELOW it.
        cases = [
            (100, "A"), (70, "A"),      # A starts at 70
            (69, "B"), (60, "B"),       # B is 60-69
            (59, "C"), (50, "C"),       # C is 50-59
            (49, "D"), (45, "D"),       # D is 45-49
            (44, "E"), (40, "E"),       # E is 40-44
            (39, "F"), (0, "F"),        # F is below 40
        ]
        for score, expected in cases:
            with self.subTest(score=score):
                self.assertEqual(analytics_service.grade_for(score), expected)

    def test_grade_points(self):
        for score, expected in [(85, 5), (65, 4), (55, 3), (47, 2), (42, 1), (10, 0)]:
            with self.subTest(score=score):
                self.assertEqual(analytics_service.grade_point(score), expected)

    def test_the_pass_mark_is_inclusive(self):
        self.assertTrue(analytics_service.is_pass(40))
        self.assertFalse(analytics_service.is_pass(39))

    def test_pass_rate(self):
        self.assertEqual(analytics_service.pass_rate([80, 60, 30, 20]), 50.0)
        self.assertEqual(analytics_service.pass_rate([80, 60]), 100.0)
        self.assertEqual(analytics_service.pass_rate([10, 20]), 0.0)

    def test_pass_rate_of_no_scores_is_none_not_zero(self):
        # A subject nobody has sat has no pass rate. Reporting 0% would
        # wrongly suggest everybody failed it.
        self.assertIsNone(analytics_service.pass_rate([]))

    def test_grade_point_average(self):
        # 85 -> 5, 65 -> 4, 45 -> 2.  (5 + 4 + 2) / 3 = 3.67
        self.assertEqual(analytics_service.grade_point_average([85, 65, 45]), 3.67)
        self.assertIsNone(analytics_service.grade_point_average([]))

    def test_gpa_rewards_crossing_a_band_boundary(self):
        # One mark apart, but a whole grade point apart. This is the
        # difference between a GPA and a mean score, and it is intentional.
        self.assertEqual(analytics_service.grade_point_average([70]), 5.0)
        self.assertEqual(analytics_service.grade_point_average([69]), 4.0)

    def test_grade_distribution_counts_each_band(self):
        counts = analytics_service.grade_distribution([85, 72, 65, 30])
        self.assertEqual(counts["A"], 2)
        self.assertEqual(counts["B"], 1)
        self.assertEqual(counts["F"], 1)

    def test_grade_distribution_always_lists_every_band(self):
        # So a printed chart keeps the same rows every time.
        counts = analytics_service.grade_distribution([85])
        self.assertEqual(set(counts), {"A", "B", "C", "D", "E", "F"})
        self.assertEqual(counts["C"], 0)


class TestSubjectAnalysis(ServiceTestCase):

    def setUp(self):
        super().setUp()
        self.make_student("ST001", "Amina Yusuf", "Computer Science", "200")
        self.make_student("ST002", "Tobi Daniel", "Biochemistry", "300")
        self.make_student("ST003", "Ngozi Bello", "Computer Science", "200")
        # Mathematics is the hard one here; Biology is the easy one.
        self.make_scores("ST001", Mathematics=30, Biology=90)
        self.make_scores("ST002", Mathematics=35, Biology=85)
        self.make_scores("ST003", Mathematics=80, Biology=88)

    def test_subject_statistics_reports_the_full_picture(self):
        data = analytics_service.subject_statistics("Mathematics")

        self.assertEqual(data["subject"], "Mathematics")
        self.assertEqual(data["statistics"]["count"], 3)
        self.assertEqual(data["statistics"]["mean"], 48.33)
        self.assertEqual(data["passed"], 1)       # only the 80
        self.assertEqual(data["failed"], 2)       # the 30 and the 35
        self.assertEqual(data["pass_rate"], 33.33)

    def test_subject_lookup_is_case_insensitive(self):
        self.assertEqual(
            analytics_service.subject_statistics("mathematics")["statistics"]["count"], 3)

    def test_a_subject_nobody_took_reports_zero_not_an_error(self):
        data = analytics_service.subject_statistics("Astrophysics")
        self.assertEqual(data["statistics"]["count"], 0)
        self.assertIsNone(data["pass_rate"])

    def test_a_blank_subject_is_an_error(self):
        with self.assertRaises(ValidationError):
            analytics_service.subject_statistics("   ")

    def test_difficulty_ranking_puts_the_hardest_subject_first(self):
        rows = analytics_service.subject_difficulty_ranking()

        self.assertEqual(rows[0]["subject"], "Mathematics")   # mean 48.33
        self.assertEqual(rows[-1]["subject"], "Biology")      # mean 87.67
        self.assertLess(rows[0]["mean"], rows[-1]["mean"])

    def test_difficulty_ranking_includes_the_spread(self):
        # Mean alone cannot distinguish "hard paper" from "class split in
        # two", so the standard deviation is reported alongside it.
        rows = analytics_service.subject_difficulty_ranking()
        maths = next(row for row in rows if row["subject"] == "Mathematics")
        self.assertIsNotNone(maths["stdev"])
        self.assertIsNotNone(maths["pass_rate"])

    def test_difficulty_ranking_with_students_but_no_scores(self):
        # Students remain registered; every score is removed. Nothing can be
        # ranked, and that must come back as an empty list rather than a crash.
        json_store.save_scores({})
        self.assertEqual(analytics_service.subject_difficulty_ranking(), [])


class TestGroupAnalysis(ServiceTestCase):

    def setUp(self):
        super().setUp()
        self.make_student("ST001", "Amina Yusuf", "Computer Science", "200")
        self.make_student("ST002", "Ngozi Bello", "Computer Science", "200")
        self.make_student("ST003", "Tobi Daniel", "Biochemistry", "300")
        self.make_scores("ST001", Mathematics=90)
        self.make_scores("ST002", Mathematics=80)
        self.make_scores("ST003", Mathematics=40)

    def test_department_performance_is_grouped_and_ranked(self):
        rows = analytics_service.department_performance()

        self.assertEqual(rows[0]["group"], "Computer Science")   # mean 85
        self.assertEqual(rows[0]["students"], 2)
        self.assertEqual(rows[0]["scores"], 2)
        self.assertEqual(rows[0]["mean"], 85.0)
        self.assertEqual(rows[1]["group"], "Biochemistry")       # mean 40

    def test_level_performance_uses_the_same_engine(self):
        rows = analytics_service.level_performance()
        self.assertEqual(rows[0]["group"], "200")
        self.assertEqual(rows[0]["mean"], 85.0)

    def test_a_group_with_no_scores_sorts_last_not_as_zero(self):
        # A department nobody has been assessed in must not be ranked as if
        # it scored 0 - that would be inventing a fact we do not have.
        self.make_student("ST004", "New Student", "Physics", "100")
        rows = analytics_service.department_performance()

        self.assertEqual(rows[-1]["group"], "Physics")
        self.assertIsNone(rows[-1]["mean"])


class TestAtRisk(ServiceTestCase):

    def setUp(self):
        super().setUp()
        self.make_student("ST001", "Strong Student", "Computer Science", "200")
        self.make_student("ST002", "Weak Student", "Computer Science", "200")
        self.make_student("ST003", "Mixed Student", "Biochemistry", "300")
        self.make_student("ST004", "Unassessed Student", "Physics", "100")

        self.make_scores("ST001", Mathematics=85, Biology=90)      # safe
        self.make_scores("ST002", Mathematics=30, Biology=35)      # both triggers
        self.make_scores("ST003", Mathematics=30, Biology=38, Physics=95)  # 2 fails
        # ST004 deliberately has no scores at all.

    def test_a_low_average_flags_a_student(self):
        flagged = {row["student_id"] for row in analytics_service.at_risk_students()}
        self.assertIn("ST002", flagged)

    def test_multiple_failures_flag_a_student_even_with_a_decent_average(self):
        # ST003 averages 54.33, comfortably above the 45 threshold, but is
        # failing two subjects. This is why there are two independent
        # triggers rather than one: an average alone would miss this student
        # entirely.
        rows = {row["student_id"]: row for row in analytics_service.at_risk_students()}

        self.assertIn("ST003", rows)
        self.assertGreater(rows["ST003"]["average"], analytics_service.AT_RISK_AVERAGE)
        self.assertEqual(rows["ST003"]["failed_count"], 2)

    def test_a_strong_student_is_not_flagged(self):
        flagged = {row["student_id"] for row in analytics_service.at_risk_students()}
        self.assertNotIn("ST001", flagged)

    def test_a_student_with_no_scores_is_not_flagged(self):
        # No evidence is not evidence of failure. Flagging ST004 would be
        # accusing someone on the basis of missing data.
        flagged = {row["student_id"] for row in analytics_service.at_risk_students()}
        self.assertNotIn("ST004", flagged)

    def test_every_flag_carries_its_reasons(self):
        # The verdict is useless without the reasoning - a tutor cannot act on
        # "ST002 is at risk" but can act on "failing Biology and Mathematics".
        rows = {row["student_id"]: row for row in analytics_service.at_risk_students()}

        reasons = rows["ST002"]["reasons"]
        self.assertTrue(reasons)
        self.assertTrue(any("average" in reason for reason in reasons))
        self.assertTrue(any("failing" in reason for reason in reasons))
        # The failing subjects are named, not just counted.
        self.assertIn("Mathematics", " ".join(reasons))

    def test_the_worst_student_is_listed_first(self):
        rows = analytics_service.at_risk_students()
        averages = [row["average"] for row in rows]
        self.assertEqual(averages, sorted(averages))

    def test_the_thresholds_can_be_tightened(self):
        # Passing arguments rather than editing constants means a tutor can
        # explore the data without anybody touching the source.
        strict = analytics_service.at_risk_students(average_below=100, min_failures=99)
        self.assertEqual(len(strict), 3)   # every assessed student now qualifies

        loose = analytics_service.at_risk_students(average_below=1, min_failures=99)
        self.assertEqual(loose, [])


class TestStudentStanding(ServiceTestCase):

    def setUp(self):
        super().setUp()
        self.make_student("ST001", "Amina Yusuf", "Computer Science", "200")
        self.make_student("ST002", "Tobi Daniel", "Biochemistry", "300")
        self.make_student("ST003", "Ngozi Bello", "Computer Science", "200")
        self.make_scores("ST001", Mathematics=80, Biology=40)
        self.make_scores("ST002", Mathematics=50, Biology=60)
        self.make_scores("ST003", Mathematics=20, Biology=50)

    def test_standing_reports_the_student_against_the_cohort(self):
        data = analytics_service.student_standing("ST001")

        self.assertEqual(data["student"]["student_id"], "ST001")
        self.assertEqual(data["subject_count"], 2)
        self.assertEqual(data["average"], 60.0)
        self.assertEqual(data["cohort_average"], 50.0)   # all six scores
        self.assertGreater(data["z_score"], 0)           # above average

    def test_each_subject_is_compared_against_that_subject_only(self):
        # THE POINT OF THIS REPORT.
        # ST001 is above average overall (60 vs 50), but their Biology mark of
        # 40 is BELOW the Biology average of 50. An overall average hides that
        # completely, and it is exactly the subject about to fail them.
        data = analytics_service.student_standing("ST001")
        subjects = {row["subject"]: row for row in data["subjects"]}

        self.assertEqual(subjects["Mathematics"]["subject_mean"], 50.0)
        self.assertEqual(subjects["Mathematics"]["difference"], 30.0)   # well above

        self.assertEqual(subjects["Biology"]["subject_mean"], 50.0)
        self.assertEqual(subjects["Biology"]["difference"], -10.0)      # below
        self.assertTrue(subjects["Biology"]["passed"])                  # but still a pass

    def test_subjects_are_listed_alphabetically(self):
        data = analytics_service.student_standing("ST001")
        names = [row["subject"] for row in data["subjects"]]
        self.assertEqual(names, sorted(names))

    def test_a_below_average_student_gets_a_negative_z_score(self):
        data = analytics_service.student_standing("ST003")   # average 35
        self.assertLess(data["z_score"], 0)

    def test_standing_for_a_student_with_no_scores(self):
        self.make_student("ST004", "New Student", "Physics", "100")
        data = analytics_service.student_standing("ST004")

        self.assertEqual(data["subject_count"], 0)
        self.assertIsNone(data["average"])
        self.assertIsNone(data["grade"])
        self.assertEqual(data["subjects"], [])

    def test_whole_school_grades(self):
        data = analytics_service.whole_school_grades()

        self.assertEqual(data["count"], 6)
        self.assertEqual(data["statistics"]["mean"], 50.0)
        self.assertEqual(sum(data["grades"].values()), 6)
        self.assertEqual(sum(data["histogram"].values()), 6)


class TestFormatting(ServiceTestCase):
    """The format_* functions must never crash, including on empty data.

    These are "smoke tests": they do not check exact wording, because that
    would break every time we improved a label. They check the thing that
    actually matters - that rendering a report with awkward or missing data
    produces a string instead of an exception in front of the user.
    """

    def test_formatters_survive_an_empty_database(self):
        self.assertIn("No scores", analytics_service.format_whole_school_grades(
            analytics_service.whole_school_grades()))
        self.assertIn("No students", analytics_service.format_at_risk([]))
        self.assertIn("no scores to chart", analytics_service.format_bar_chart({}).lower())

    def test_bar_chart_draws_something_for_every_nonzero_count(self):
        chart = analytics_service.format_bar_chart({"A": 5, "B": 1, "C": 0})
        lines = chart.splitlines()
        self.assertIn("#", lines[0])      # the biggest bar
        self.assertIn("#", lines[1])      # a count of 1 still shows a mark
        self.assertNotIn("#", lines[2])   # a count of 0 shows nothing

    def test_formatters_render_real_data(self):
        self.make_student("ST001", "Amina Yusuf")
        # Two failures, so the at-risk formatter has something to render.
        # (85 and 30 alone would NOT flag this student: the average is 57.5
        # and there is only one failure - correctly below both thresholds.)
        self.make_scores("ST001", Mathematics=85, Biology=30, Physics=20)

        self.assertIn("Mathematics", analytics_service.format_subject_statistics(
            analytics_service.subject_statistics("Mathematics")))
        self.assertIn("Amina Yusuf", analytics_service.format_student_standing(
            analytics_service.student_standing("ST001")))
        self.assertIn("Amina Yusuf", analytics_service.format_at_risk(
            analytics_service.at_risk_students()))
        self.assertIn("Mathematics", analytics_service.format_difficulty_ranking(
            analytics_service.subject_difficulty_ranking()))
        self.assertIn("department", analytics_service.format_group_performance(
            analytics_service.department_performance(), "department"))


if __name__ == "__main__":
    unittest.main()
