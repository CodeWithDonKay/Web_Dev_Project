"""Tests for services/score_service.py - manual entry and the CSV pipeline.

The CSV import is the most intricate piece of logic in the project, so it gets
the most tests. What matters is not that a clean file works - it is that a
DIRTY file behaves predictably: good rows saved, bad rows reported with the
right line number, and nothing lost or silently mangled.
"""

from __future__ import annotations

import unittest

from services import DuplicateError, NotFoundError, ValidationError
from services import score_service
from storage import json_store
from tests.support import ServiceTestCase


class TestScoreValidation(ServiceTestCase):

    def test_whole_numbers_are_stored_as_integers(self):
        # Keeps the JSON file tidy: 85, not 85.0.
        self.assertEqual(score_service.validate_score("85"), 85)
        self.assertIsInstance(score_service.validate_score("85"), int)

    def test_decimals_are_preserved(self):
        self.assertEqual(score_service.validate_score("78.5"), 78.5)

    def test_the_boundaries_are_inclusive(self):
        self.assertEqual(score_service.validate_score("0"), 0)
        self.assertEqual(score_service.validate_score("100"), 100)

    def test_out_of_range_scores_are_rejected(self):
        for bad in ("-1", "101", "250", "1000"):
            with self.subTest(score=bad):
                with self.assertRaises(ValidationError):
                    score_service.validate_score(bad)

    def test_non_numeric_scores_are_rejected(self):
        # "9O" is the classic one: a capital letter O typed instead of a zero.
        for bad in ("eighty", "", "   ", "9O", "abc", "--5"):
            with self.subTest(score=bad):
                with self.assertRaises(ValidationError):
                    score_service.validate_score(bad)

    def test_subjects_are_stored_in_title_case(self):
        # This is what makes subject aggregation trustworthy: without it,
        # "maths", "Maths" and "MATHS" would be three different subjects and
        # every subject average would be computed over a fraction of the data.
        self.assertEqual(score_service.validate_subject("  mathematics "), "Mathematics")
        self.assertEqual(score_service.validate_subject("DATA structures"), "Data Structures")

    def test_invalid_subjects_are_rejected(self):
        for bad in ("", "   ", "1", "123"):
            with self.subTest(subject=bad):
                with self.assertRaises(ValidationError):
                    score_service.validate_subject(bad)


class TestManualEntry(ServiceTestCase):

    def setUp(self):
        super().setUp()
        self.make_student("ST001", "Amina Yusuf")

    def test_recording_a_score_appends_it(self):
        score_service.record_score("ST001", "Mathematics", "85")

        entries = score_service.get_scores("ST001")
        self.assertEqual(entries, [{"subject": "Mathematics", "score": 85}])

    def test_several_scores_build_up_a_list(self):
        self.make_scores("ST001", Mathematics=85, Programming=91)
        self.assertEqual(len(score_service.get_scores("ST001")), 2)

    def test_a_score_for_an_unregistered_student_is_refused(self):
        # The brief requires this: scores must belong to a real student.
        with self.assertRaises(NotFoundError):
            score_service.record_score("ST999", "Mathematics", "85")

        # And nothing was written for that phantom student.
        self.assertEqual(json_store.load_scores(), {})

    def test_an_identical_subject_and_score_is_a_duplicate(self):
        score_service.record_score("ST001", "Mathematics", "85")
        with self.assertRaises(DuplicateError):
            score_service.record_score("ST001", "Mathematics", "85")

        self.assertEqual(len(score_service.get_scores("ST001")), 1)

    def test_the_same_subject_with_a_different_score_is_allowed(self):
        # A resit is legitimate. Our duplicate rule is deliberately the exact
        # triple (student + subject + score), not just (student + subject).
        score_service.record_score("ST001", "Mathematics", "85")
        score_service.record_score("ST001", "Mathematics", "72")
        self.assertEqual(len(score_service.get_scores("ST001")), 2)

    def test_an_invalid_score_saves_nothing(self):
        with self.assertRaises(ValidationError):
            score_service.record_score("ST001", "Mathematics", "250")
        self.assertEqual(score_service.get_scores("ST001"), [])

    def test_get_scores_for_a_student_with_none(self):
        # Returns an empty list, not None, so callers can loop without a guard.
        self.assertEqual(score_service.get_scores("ST001"), [])


class TestCsvImport(ServiceTestCase):

    def setUp(self):
        super().setUp()
        # Note the digit-free names: validate_name rejects numerals, so
        # "Student Number1" would (correctly) fail. Test fixtures have to obey
        # the same rules as real input - if they do not, you end up weakening a
        # validator to make a test pass, which is exactly backwards.
        self.make_student("ST001", "Amina Yusuf")
        self.make_student("ST002", "Tobi Daniel")
        self.make_student("ST003", "Ngozi Bello")

    def test_a_clean_file_imports_every_row(self):
        path = self.write_csv(
            "student_id,subject,score\n"
            "ST001,Mathematics,85\n"
            "ST002,Biology,74\n"
            "ST003,Physics,66\n"
        )

        summary = score_service.import_scores_from_csv(path)

        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["imported"], 3)
        self.assertEqual(summary["rejected"], 0)
        self.assertEqual(summary["errors"], [])

    def test_bad_rows_are_rejected_but_good_rows_still_import(self):
        # THE CENTRAL BEHAVIOUR OF THE IMPORT.
        # A 200-row file must not fail entirely because row 3 has a typo.
        path = self.write_csv(
            "student_id,subject,score\n"
            "ST001,Mathematics,85\n"      # row 2 - fine
            "ST999,Mathematics,70\n"      # row 3 - no such student
            "ST002,Physics,250\n"         # row 4 - out of range
            "ST003,,66\n"                 # row 5 - no subject
            "ST002,Biology,eighty\n"      # row 6 - not a number
            "ST003,Chemistry,74\n"        # row 7 - fine
        )

        summary = score_service.import_scores_from_csv(path)

        self.assertEqual(summary["total"], 6)
        self.assertEqual(summary["imported"], 2)
        self.assertEqual(summary["rejected"], 4)
        # The two good rows really are saved.
        self.assertEqual(len(score_service.get_scores("ST001")), 1)
        self.assertEqual(len(score_service.get_scores("ST003")), 1)

    def test_rejection_messages_carry_the_real_line_number(self):
        # Row 1 is the header, so the first data row is line 2. Reporting the
        # true line number is what lets a tutor open the file and fix it.
        path = self.write_csv(
            "student_id,subject,score\n"
            "ST001,Mathematics,85\n"      # row 2
            "ST001,Physics,999\n"         # row 3 - the bad one
        )

        summary = score_service.import_scores_from_csv(path)

        self.assertEqual(len(summary["errors"]), 1)
        self.assertTrue(summary["errors"][0].startswith("Row 3:"))

    def test_messy_but_valid_rows_are_cleaned_rather_than_rejected(self):
        # Stray spaces and lower-case subjects are normalised, not thrown out.
        # Being strict about *meaning* and forgiving about *formatting* is the
        # distinction that makes an importer usable.
        path = self.write_csv(
            "student_id,subject,score\n"
            "  st001 , mathematics ,  85  \n"
        )

        summary = score_service.import_scores_from_csv(path)

        self.assertEqual(summary["imported"], 1)
        self.assertEqual(score_service.get_scores("ST001"),
                         [{"subject": "Mathematics", "score": 85}])

    def test_headers_are_matched_case_insensitively(self):
        path = self.write_csv(
            "Student ID,SUBJECT,Score\n"
            "ST001,Mathematics,85\n"
        )
        self.assertEqual(score_service.import_scores_from_csv(path)["imported"], 1)

    def test_a_duplicate_within_the_same_file_is_caught(self):
        # Both rows are individually valid; the second duplicates the first.
        # This works because the duplicate check reads the live dictionary we
        # are appending to as the loop runs.
        path = self.write_csv(
            "student_id,subject,score\n"
            "ST001,Mathematics,85\n"
            "ST001,Mathematics,85\n"
        )

        summary = score_service.import_scores_from_csv(path)

        self.assertEqual(summary["imported"], 1)
        self.assertEqual(summary["rejected"], 1)
        self.assertIn("duplicate", summary["errors"][0])

    def test_importing_the_same_file_twice_imports_nothing_the_second_time(self):
        # The realistic accident: a tutor runs the import again. Every row is
        # now a duplicate of what is already stored, so nothing is doubled.
        path = self.write_csv(
            "student_id,subject,score\n"
            "ST001,Mathematics,85\n"
            "ST002,Biology,74\n"
        )

        first = score_service.import_scores_from_csv(path)
        second = score_service.import_scores_from_csv(path)

        self.assertEqual(first["imported"], 2)
        self.assertEqual(second["imported"], 0)
        self.assertEqual(second["rejected"], 2)
        self.assertEqual(len(score_service.get_scores("ST001")), 1)

    def test_blank_lines_are_skipped_not_counted(self):
        # Text editors love to leave trailing newlines.
        path = self.write_csv(
            "student_id,subject,score\n"
            "ST001,Mathematics,85\n"
            "\n"
            "\n"
        )
        summary = score_service.import_scores_from_csv(path)
        self.assertEqual(summary["total"], 1)
        self.assertEqual(summary["imported"], 1)

    def test_a_missing_file_is_reported_clearly(self):
        with self.assertRaises(NotFoundError) as caught:
            score_service.import_scores_from_csv(self.data_dir / "nope.csv")
        self.assertIn("nope.csv", str(caught.exception))

    def test_missing_required_columns_are_reported_by_name(self):
        path = self.write_csv("student_id,subject\nST001,Mathematics\n")

        with self.assertRaises(ValidationError) as caught:
            score_service.import_scores_from_csv(path)

        self.assertIn("score", str(caught.exception))

    def test_a_header_only_file_is_an_error(self):
        path = self.write_csv("student_id,subject,score\n")
        with self.assertRaises(ValidationError):
            score_service.import_scores_from_csv(path)

    def test_an_empty_file_is_an_error(self):
        path = self.write_csv("")
        with self.assertRaises(ValidationError):
            score_service.import_scores_from_csv(path)

    def test_an_excel_byte_order_mark_does_not_break_the_header(self):
        # Excel prefixes CSVs it saves with an invisible BOM character. With a
        # plain utf-8 read the first header becomes "﻿student_id" and
        # every lookup fails for no visible reason. encoding="utf-8-sig"
        # handles it - this test is the proof, and it would have been a
        # miserable bug to find in a live demo.
        path = self.data_dir / "excel.csv"
        path.write_text(
            "student_id,subject,score\nST001,Mathematics,85\n",
            encoding="utf-8-sig",
        )

        self.assertEqual(score_service.import_scores_from_csv(path)["imported"], 1)

    def test_a_failed_import_leaves_the_database_untouched(self):
        self.make_scores("ST001", Mathematics=85)
        before = json_store.load_scores()

        path = self.write_csv("student_id,subject,score\nST999,Physics,70\n")
        summary = score_service.import_scores_from_csv(path)

        self.assertEqual(summary["imported"], 0)
        self.assertEqual(json_store.load_scores(), before)


if __name__ == "__main__":
    unittest.main()
