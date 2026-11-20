"""Shared setup for the tests that touch the database.

THE PROBLEM THIS SOLVES
-----------------------
A test that registers a student has to write to students.json somewhere. If it
wrote to the real one, running the tests would corrupt the demonstration data
we submit - and worse, tests would start passing or failing depending on what
happened to be in that file. A test that depends on leftover state from an
earlier run is the classic "flaky test", and it is worse than no test at all
because it teaches you to ignore failures.

THE SOLUTION: A FRESH TEMPORARY FOLDER PER TEST
-----------------------------------------------
`setUp` runs before EVERY test method and points the storage layer at a brand
new empty folder. `tearDown` runs after every test and deletes it.

So each test starts from a guaranteed empty database and cannot see anything
another test did. Tests become *independent* and *repeatable* - they pass in
any order, run individually or all together, on any machine, every time.

This only works because `storage/json_store.py` resolves its data folder when
it is needed rather than hard-coding it at import time. That design seam exists
precisely so this file can exist; see the long comment in json_store.py.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from services import score_service, student_service
from storage import json_store


class ServiceTestCase(unittest.TestCase):
    """Base class for any test that reads or writes the JSON database."""

    def setUp(self) -> None:
        """Give this one test its own empty data folder."""
        # TemporaryDirectory() creates a real folder and remembers how to
        # delete it. Keeping the object on `self` keeps it alive for the test.
        self._temp_dir = tempfile.TemporaryDirectory(prefix="school_test_")
        self.data_dir = Path(self._temp_dir.name)
        json_store.set_data_dir(self.data_dir)

    def tearDown(self) -> None:
        """Undo the redirect and delete the folder, whatever the test did.

        tearDown runs even when a test FAILS or raises, so a broken test can
        never leave the storage layer pointing at a deleted folder and break
        every test that follows it.
        """
        json_store.reset_data_dir()
        self._temp_dir.cleanup()

    # --- Small builders, so the tests themselves stay about one idea each ---
    #
    # Without these, every test would open with four lines of near-identical
    # setup and the actual point of the test would be buried. Default
    # arguments mean a test overrides only the field it cares about.

    def make_student(self, student_id: str = "ST001", name: str = "Amina Yusuf",
                     department: str = "Computer Science",
                     level: str = "200") -> dict:
        """Register one student and return the stored record."""
        return student_service.register_student(student_id, name, department, level)

    def make_scores(self, student_id: str, **subject_scores) -> None:
        """Record several scores for one student in a single call.

            self.make_scores("ST001", Mathematics=85, Programming=91)

        `**subject_scores` collects the keyword arguments into a dictionary,
        which is why the subject names can be written as argument names. Note
        that this limits subjects to single words - fine for tests, and the
        readability is worth it.
        """
        for subject, score in subject_scores.items():
            score_service.record_score(student_id, subject, score)

    def write_csv(self, text: str, name: str = "scores.csv") -> Path:
        """Write a CSV file into this test's temporary folder and return its path.

        `textwrap`-free on purpose: the tests pass their CSV content as a
        plain string so that what you read in the test is exactly what lands
        on disk, whitespace included. That matters when the thing being tested
        IS the whitespace handling.
        """
        path = self.data_dir / name
        path.write_text(text, encoding="utf-8")
        return path
