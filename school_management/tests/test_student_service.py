"""Tests for services/student_service.py and storage/json_store.py.

Every test here runs against a fresh empty temporary folder - see
tests/support.py for how and why.
"""

from __future__ import annotations

import json
import unittest

from services import DuplicateError, NotFoundError, ValidationError
from services import student_service
from storage import json_store
from tests.support import ServiceTestCase


class TestRegistration(ServiceTestCase):

    def test_registering_a_student_stores_the_record(self):
        student = self.make_student("ST001", "Amina Yusuf", "Computer Science", "200")

        self.assertEqual(student["student_id"], "ST001")
        self.assertEqual(student["name"], "Amina Yusuf")
        # And it really reached the disk, not just the return value:
        self.assertEqual(json_store.load_students()["ST001"], student)

    def test_the_student_id_is_used_as_the_dictionary_key(self):
        # The design depends on this: the key and the id field must agree, or
        # lookups and scores would drift apart. The brief's own example file
        # has them disagreeing, which is why it is worth a test.
        self.make_student("ST001")
        stored = json_store.load_students()
        self.assertEqual(list(stored.keys()), ["ST001"])
        self.assertEqual(stored["ST001"]["student_id"], "ST001")

    def test_input_is_normalised_on_the_way_in(self):
        # Lower-case id -> upper, lower-case department -> Title Case,
        # doubled spaces collapsed. Normalising at the door is what makes
        # every later filter and grouping reliable.
        student = student_service.register_student(
            "st002", "  Tobi   Daniel ", "biochemistry", "300")

        self.assertEqual(student["student_id"], "ST002")
        self.assertEqual(student["name"], "Tobi Daniel")
        self.assertEqual(student["department"], "Biochemistry")

    def test_duplicate_id_is_rejected_and_names_the_existing_student(self):
        self.make_student("ST001", "Amina Yusuf")

        with self.assertRaises(DuplicateError) as caught:
            self.make_student("ST001", "Someone Else")

        # The message must be useful, not just "duplicate".
        self.assertIn("Amina Yusuf", str(caught.exception))
        # And the original record must be untouched.
        self.assertEqual(json_store.load_students()["ST001"]["name"], "Amina Yusuf")

    def test_a_rejected_registration_saves_nothing(self):
        # Validation happens BEFORE any mutation, so a failure must leave the
        # database exactly as it was.
        with self.assertRaises(ValidationError):
            self.make_student("ST001", "Amina Yusuf", "Computer Science", "999")

        self.assertEqual(json_store.load_students(), {})

    def test_invalid_values_are_rejected(self):
        # subTest reports each case separately, so one failure does not hide
        # the others and the output names the exact input that broke.
        bad_cases = {
            "id has a letter in the middle": ("ST0X9", "Ok Name", "Physics", "200"),
            "id has no digits": ("ABCDEF", "Ok Name", "Physics", "200"),
            "id is blank": ("", "Ok Name", "Physics", "200"),
            "name is blank": ("ST003", "   ", "Physics", "200"),
            "name is numeric": ("ST003", "12345", "Physics", "200"),
            "name too short": ("ST003", "A", "Physics", "200"),
            "department blank": ("ST003", "Ok Name", "", "200"),
            "level not allowed": ("ST003", "Ok Name", "Physics", "650"),
            "level blank": ("ST003", "Ok Name", "Physics", ""),
        }
        for label, arguments in bad_cases.items():
            with self.subTest(case=label):
                with self.assertRaises(ValidationError):
                    student_service.register_student(*arguments)

    def test_names_with_hyphens_and_apostrophes_are_accepted(self):
        # Real names must not be rejected by an over-strict pattern. This is
        # the test that stops someone "tightening" the regex to letters only.
        for name in ("Ngozi Okonkwo-Bello", "O'Brien Ade", "J. Adewale"):
            with self.subTest(name=name):
                json_store.save_students({})   # clear between cases
                student = self.make_student("ST001", name)
                self.assertEqual(student["name"], name)

    def test_level_accepts_an_l_prefix(self):
        student = self.make_student("ST001", "Amina Yusuf", "Physics", "L300")
        self.assertEqual(student["level"], "300")


class TestRetrieval(ServiceTestCase):

    def test_get_student_raises_for_an_unknown_id(self):
        with self.assertRaises(NotFoundError):
            student_service.get_student("ST404")

    def test_find_student_returns_none_for_an_unknown_id(self):
        # The deliberate difference between the two lookups: find_student
        # treats "missing" as a normal answer, get_student treats it as fatal.
        self.assertIsNone(student_service.find_student("ST404"))

    def test_lookup_is_case_insensitive(self):
        self.make_student("ST001")
        self.assertIsNotNone(student_service.find_student("st001"))

    def test_student_exists(self):
        self.make_student("ST001")
        self.assertTrue(student_service.student_exists("ST001"))
        self.assertFalse(student_service.student_exists("ST999"))

    def test_list_students_is_sorted_by_id(self):
        # Stable ordering matters: a report that shuffles between runs is
        # impossible to compare against yesterday's.
        self.make_student("ST003", "Third Student")
        self.make_student("ST001", "First Student")
        self.make_student("ST002", "Second Student")

        ids = [s["student_id"] for s in student_service.list_students()]
        self.assertEqual(ids, ["ST001", "ST002", "ST003"])

    def test_list_students_on_an_empty_database(self):
        self.assertEqual(student_service.list_students(), [])


class TestFiltering(ServiceTestCase):

    def setUp(self):
        super().setUp()   # must call the base class or there is no temp folder
        self.make_student("ST001", "Amina Yusuf", "Computer Science", "200")
        self.make_student("ST002", "Tobi Daniel", "Biochemistry", "300")
        self.make_student("ST003", "Ngozi Bello", "Computer Science", "300")

    def test_no_filters_returns_everybody(self):
        self.assertEqual(len(student_service.filter_students()), 3)

    def test_filter_by_department(self):
        matches = student_service.filter_students(department="Computer Science")
        self.assertEqual({s["student_id"] for s in matches}, {"ST001", "ST003"})

    def test_filter_by_level(self):
        matches = student_service.filter_students(level="300")
        self.assertEqual({s["student_id"] for s in matches}, {"ST002", "ST003"})

    def test_filters_combine_with_and_not_or(self):
        # Both conditions must hold - only ST003 is a 300-level CS student.
        matches = student_service.filter_students(
            department="Computer Science", level="300")
        self.assertEqual([s["student_id"] for s in matches], ["ST003"])

    def test_filter_is_case_insensitive(self):
        # A tutor types "computer science"; the stored value is Title Case.
        matches = student_service.filter_students(department="computer science")
        self.assertEqual(len(matches), 2)

    def test_filter_by_partial_name(self):
        matches = student_service.filter_students(name_contains="bello")
        self.assertEqual([s["student_id"] for s in matches], ["ST003"])

    def test_filter_with_no_matches_returns_empty_list(self):
        self.assertEqual(student_service.filter_students(department="Astronomy"), [])


class TestUpdating(ServiceTestCase):

    def setUp(self):
        super().setUp()
        self.make_student("ST001", "Emeka Obi", "Computer Science", "300")

    def test_update_preserves_the_fields_it_was_not_asked_to_change(self):
        # THE MOST IMPORTANT TEST IN THIS FILE.
        # The brief says the update "must not wipe the record and recreate it
        # blindly". This proves it: we change two fields and the third
        # survives untouched.
        updated = student_service.update_student("ST001", {
            "name": "Emeka Obi Junior",
            "level": "400",
        })

        self.assertEqual(updated["name"], "Emeka Obi Junior")
        self.assertEqual(updated["level"], "400")
        self.assertEqual(updated["department"], "Computer Science")  # preserved
        self.assertEqual(updated["student_id"], "ST001")             # preserved

    def test_blank_values_mean_keep_the_current_value(self):
        # main.py always sends all three fields; the user may have pressed
        # Enter on some of them.
        updated = student_service.update_student("ST001", {
            "name": "",
            "department": "",
            "level": "500",
        })
        self.assertEqual(updated["name"], "Emeka Obi")
        self.assertEqual(updated["level"], "500")

    def test_the_change_is_written_to_disk(self):
        student_service.update_student("ST001", {"level": "400"})
        self.assertEqual(json_store.load_students()["ST001"]["level"], "400")

    def test_new_values_are_validated(self):
        with self.assertRaises(ValidationError):
            student_service.update_student("ST001", {"level": "999"})
        # ...and nothing changed.
        self.assertEqual(json_store.load_students()["ST001"]["level"], "300")

    def test_student_id_cannot_be_changed(self):
        # It is the dictionary key and every score is filed under it, so this
        # would be a rename, not an update. We forbid it explicitly rather
        # than half-implementing it.
        with self.assertRaises(ValidationError) as caught:
            student_service.update_student("ST001", {"student_id": "ST999"})
        self.assertIn("cannot be updated", str(caught.exception))

    def test_unknown_field_is_rejected_rather_than_ignored(self):
        with self.assertRaises(ValidationError):
            student_service.update_student("ST001", {"favourite_colour": "blue"})

    def test_update_with_nothing_supplied_is_an_error(self):
        with self.assertRaises(ValidationError):
            student_service.update_student("ST001", {"name": "", "level": ""})

    def test_update_with_identical_values_is_an_error(self):
        # Telling the user "nothing changed" is better than silently writing
        # the file and claiming success.
        with self.assertRaises(ValidationError):
            student_service.update_student("ST001", {"level": "300"})

    def test_update_of_an_unknown_student(self):
        with self.assertRaises(NotFoundError):
            student_service.update_student("ST404", {"level": "400"})

    def test_updated_values_are_normalised(self):
        updated = student_service.update_student("ST001", {"department": "physics"})
        self.assertEqual(updated["department"], "Physics")


class TestJsonStore(ServiceTestCase):
    """The storage layer's own behaviour: missing files, bad files, atomicity."""

    def test_missing_files_are_created_empty(self):
        # A brand new installation must just work, not crash.
        self.assertEqual(json_store.load_students(), {})
        self.assertEqual(json_store.load_scores(), {})
        self.assertTrue(json_store.students_file().exists())

    def test_saved_data_survives_a_reload(self):
        json_store.save_students({"ST001": {"student_id": "ST001"}})
        self.assertEqual(json_store.load_students(), {"ST001": {"student_id": "ST001"}})

    def test_a_corrupt_file_is_preserved_not_overwritten(self):
        # The behaviour that protects a tutor from losing everything to a
        # stray keystroke in a text editor.
        path = json_store.students_file()
        path.write_text('{"ST001": {"name": broken', encoding="utf-8")

        result = json_store.load_students()

        self.assertEqual(result, {})                                   # usable again
        self.assertTrue(path.with_suffix(".json.corrupt").exists())    # evidence kept
        # And the rescued copy still holds the original broken text.
        self.assertIn("broken",
                      path.with_suffix(".json.corrupt").read_text(encoding="utf-8"))

    def test_a_top_level_list_is_rejected_loudly(self):
        # Our whole design assumes a JSON object at the top level. Failing
        # clearly here beats a confusing TypeError three layers up.
        json_store.students_file().write_text('["not", "a", "dict"]', encoding="utf-8")
        with self.assertRaises(ValueError):
            json_store.load_students()

    def test_no_temporary_file_is_left_behind(self):
        # The atomic write uses a .tmp file; it must always be renamed away.
        json_store.save_students({})
        leftovers = list(self.data_dir.glob("*.tmp"))
        self.assertEqual(leftovers, [])

    def test_written_json_is_human_readable(self):
        # indent=2 is a deliberate choice so a tutor can open the file.
        json_store.save_students({"ST001": {"student_id": "ST001"}})
        text = json_store.students_file().read_text(encoding="utf-8")
        self.assertIn("\n  ", text)
        # And it is still valid JSON, of course.
        self.assertEqual(json.loads(text)["ST001"]["student_id"], "ST001")

    def test_non_ascii_characters_are_stored_as_themselves(self):
        # ensure_ascii=False, so names are readable in the file.
        json_store.save_students({"ST001": {"name": "Zoë Ngô"}})
        text = json_store.students_file().read_text(encoding="utf-8")
        self.assertIn("Zoë Ngô", text)

    def test_data_dir_override_takes_priority(self):
        # Proves the seam the whole test suite depends on actually works.
        self.assertEqual(json_store.data_dir(), self.data_dir)
        json_store.reset_data_dir()
        self.assertEqual(json_store.data_dir(), json_store.DEFAULT_DATA_DIR)
        json_store.set_data_dir(self.data_dir)   # restore for tearDown


if __name__ == "__main__":
    unittest.main()
