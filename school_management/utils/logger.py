"""Application-wide logging setup.

WHY THIS MODULE EXISTS
----------------------
Every part of the app needs to record what happened: who was registered, which
CSV row was rejected, which file was missing. If each module configured its own
logging we would repeat the same setup code everywhere (a DRY violation) and
risk writing to different files in different formats.

So this module does the configuration exactly ONCE and hands out ready-to-use
logger objects to anybody who asks.

KEY IDEA: print() vs logging
----------------------------
    print()   -> a message for the human using the CLI *right now*
    logging   -> a permanent record on disk for auditing/debugging *later*

They are not the same thing and we use both, for different purposes. Notice
below that we deliberately do NOT attach a console handler: if we did, log
lines would be interleaved with the menu and make the CLI unreadable.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Where does the log file live?
#
# __file__            -> ".../school_management/utils/logger.py"
# .resolve()          -> turns it into a full absolute path (no "..", no symlinks)
# .parent             -> ".../school_management/utils"
# .parent.parent      -> ".../school_management"   <-- our project root
#
# We build the path from __file__ instead of using a relative path like
# "app.log" because a relative path is resolved against the *current working
# directory*. That means `python main.py` and `python school_management/main.py`
# would write to two different places. Anchoring to __file__ makes the location
# stable no matter where the program is launched from.
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOG_FILE = BASE_DIR / "app.log"

# Setting this environment variable redirects the log somewhere else. The
# automated tests use it so that running them does not append dozens of noisy
# lines to the real app.log that we submit as a deliverable.
LOG_FILE_ENV_VAR = "SCHOOL_LOG_FILE"

# The name of our "root" logger. Every logger we hand out is a child of this
# one (e.g. "school.student_service"), and children inherit the parent's
# handlers. That is why we only have to configure this single logger.
ROOT_LOGGER_NAME = "school"

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)-24s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def log_file() -> Path:
    """The log file currently in use: the environment variable, or the default."""
    from_environment = os.environ.get(LOG_FILE_ENV_VAR)
    return Path(from_environment) if from_environment else DEFAULT_LOG_FILE


def _configure_root_logger() -> logging.Logger:
    """Attach a file handler to our root logger, but only the first time.

    This function is called every time somebody asks for a logger. Without the
    `if root.handlers:` guard we would attach a NEW file handler on every call,
    and each log message would then be written 2x, 3x, 4x... times. This is one
    of the most common logging bugs in Python, so the guard matters.
    """
    root = logging.getLogger(ROOT_LOGGER_NAME)

    if root.handlers:  # already configured -> nothing to do
        return root

    root.setLevel(logging.INFO)  # record INFO, WARNING, ERROR, CRITICAL

    # `propagate = False` stops our records from also travelling up to Python's
    # global root logger, which could print them to the screen.
    root.propagate = False

    destination = log_file()
    destination.parent.mkdir(parents=True, exist_ok=True)

    # A handler decides *where* a log record goes. FileHandler -> a file.
    # encoding="utf-8" so names with accents/non-English characters survive.
    file_handler = logging.FileHandler(destination, encoding="utf-8")

    # A formatter decides *what each line looks like*.
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))

    root.addHandler(file_handler)
    return root


def get_logger(module_name: str) -> logging.Logger:
    """Return a logger for one module.

    Usage inside any other file:

        from utils.logger import get_logger
        log = get_logger(__name__)
        log.info("Student ST001 registered")

    Passing `__name__` means each module's messages are tagged with the module
    they came from, so the log file tells you not just *what* happened but
    *which part of the system* said it.
    """
    _configure_root_logger()

    # Strip any package prefix so "services.student_service" logs as
    # "student_service" - shorter and easier to scan in the log file.
    short_name = module_name.rsplit(".", 1)[-1]
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{short_name}")
