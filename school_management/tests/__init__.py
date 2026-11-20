"""The automated test suite.

Run every test from inside the school_management folder:

    python3 -m unittest discover -s tests -v

Or a single file:

    python3 -m unittest tests.test_statistics -v


WHY `unittest` AND NOT `pytest`?
--------------------------------
`pytest` has nicer syntax, but it is a third-party package that has to be
installed. `unittest` ships with Python, so this suite runs on any machine with
Python on it and nothing else - which matters for a project whose whole premise
is "standard library only, no database, no installs".


WHY THIS FILE SETS AN ENVIRONMENT VARIABLE
------------------------------------------
`utils/logger.py` configures logging the first time any application module is
imported. If we let that happen normally, every test run would append dozens
of lines to the real `app.log` - the same app.log we submit as a deliverable
showing genuine application use.

Setting SCHOOL_LOG_FILE here redirects those writes to a throwaway file. It has
to happen in THIS file because Python imports a package's `__init__.py` before
any module inside it, so this is the earliest point we can run code - before
the test modules import the application and trigger the logging setup.

Getting the ORDER right is the whole trick, and it is a good illustration of
why import-time side effects (like configuring a logger) make code harder to
control than doing the same work in a function you call when you are ready.
"""

import os
import tempfile

# Redirect the application log for the whole test session. Writing into the
# system temp folder means it is cleaned up by the operating system and never
# touches the project folder.
os.environ.setdefault(
    "SCHOOL_LOG_FILE",
    os.path.join(tempfile.gettempdir(), "school_management_tests.log"),
)
