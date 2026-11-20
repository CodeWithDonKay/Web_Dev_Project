# CLI School Management System

A command-line application for managing student records and analysing academic
performance. Everything is stored in plain JSON files — no database server.

Built with the Python **standard library only**: `json`, `csv`, `logging`, `re`,
`math`, `argparse`, `pathlib`, `os`, `unittest`. No `pip install` step.

> **New to this project?** Read [`WALKTHROUGH.md`](WALKTHROUGH.md) instead.
> It explains how the whole thing was built, step by step, why each decision was
> made, and how to defend those decisions in an interview.

---

## Quick start

```bash
cd school_management
python3 main.py
```

Run the tests:

```bash
python3 -m unittest discover -s tests -t .      # 134 tests, ~0.3s
```

Requires Python 3.8 or newer (`python3 --version`).

> **Why `cd` first?** Python adds the folder containing the file you run to its
> import path. Running from inside `school_management/` is what lets `main.py`
> find the `services`, `storage` and `utils` packages.

If `data/` or the JSON files are missing, the app creates them on first use —
you can delete them and start clean safely.

### Command-line options

```
python3 main.py --help
python3 main.py --version
python3 main.py --data-dir /path/to/other/data    # use a different dataset
```

| Environment variable | Effect |
|---|---|
| `SCHOOL_DATA_DIR` | Where the JSON files live (same as `--data-dir`) |
| `SCHOOL_LOG_FILE` | Where `app.log` is written |

`SCHOOL_LOG_FILE` has no `--flag` equivalent on purpose: logging is configured
when the first module is imported, which happens before any argument could be
read. The test suite uses it to keep its own log out of the real one.

---

## The menu

| # | Option | What it does |
|---|--------|--------------|
| 1 | Register a new student | Adds a student after validating ID, name, department and level. Rejects duplicate IDs. |
| 2 | Update a student record | Changes only the fields you fill in. Blank fields keep their current value. |
| 3 | Record a score manually | Adds one subject score. The student must already be registered. |
| 4 | Import scores from a CSV file | Bulk-loads scores row by row, reporting every rejection with its line number. |
| 5 | List all students | Every student with their overall average. |
| 6 | Search students | Loose search across ID, name and department. |
| 7 | Filter students | Exact match on department and/or level. |
| 8 | View a student report card | Profile, every score, average, best and weakest subject. |
| 9 | Reports and analysis | Opens the analysis submenu (below). |
| 0 | Exit | Closes the program. |

### Reports and analysis (option 9)

**Finding and listing**

| # | Option |
|---|--------|
| 1 | Subject average — quick mean, highest, lowest |
| 2 | Filter scores — by subject, score range, department, level |
| 3 | Top student in a subject — optionally within a department or level |
| 4 | Rank students by average — overall, or on a single subject |

**Statistical analysis**

| # | Option |
|---|--------|
| 5 | Full subject statistics — mean, median, standard deviation, quartiles, pass rate, GPA, grade spread, histogram |
| 6 | Subject difficulty ranking — every subject from hardest to easiest |
| 7 | Performance by department — compare departments head to head |
| 8 | Performance by level — compare year groups |
| 9 | Whole-school grade distribution — the complete picture with bar charts |

**Student insight**

| # | Option |
|---|--------|
| 10 | At-risk students — who is in trouble, and *why* |
| 11 | Student standing vs cohort — z-score, percentile, subject-by-subject comparison |
| 12 | Overall summary — database health check |

Anywhere you see **"(press Enter to skip)"**, skipping means *"don't filter on
this"*. Skip everything to get everything.

---

## Project structure

```
school_management/
├── main.py                      # CLI only: menu, input, dispatch, argparse
├── README.md                    # this file
├── WALKTHROUGH.md               # how it was built, and why
│
├── services/                    # all business logic
│   ├── __init__.py              #   shared error types + text helpers
│   ├── student_service.py       #   register / fetch / update / filter students
│   ├── score_service.py         #   record scores, import CSV
│   ├── report_service.py        #   search, filter, rank, format
│   └── analytics_service.py     #   grades, pass rates, risk, standing
│
├── storage/
│   └── json_store.py            # the ONLY module that reads/writes the JSON
│
├── utils/
│   ├── csv_loader.py            # CSV files -> dictionaries
│   ├── logger.py                # logging configured once for the whole app
│   └── statistics.py            # pure maths, zero domain knowledge
│
├── tests/                       # 134 tests
│   ├── __init__.py
│   ├── support.py               #   temp-folder base class
│   ├── test_statistics.py
│   ├── test_student_service.py
│   ├── test_score_service.py
│   └── test_analytics_service.py
│
├── data/
│   ├── students.json            # student profiles
│   ├── scores.json              # score records
│   ├── sample_scores.csv        # 26 valid rows
│   └── sample_scores_messy.csv  # 11 rows with deliberate errors
│
└── app.log                      # created automatically as the app runs
```

The rule that holds it together: **each layer only calls downward.**

```
main.py  →  services/  →  storage/  and  utils/
```

`main.py` never opens a file. `json_store.py` never prints a menu.
`statistics.py` has never heard of a student.

---

## Data formats

### `data/students.json`

The student ID is both the dictionary key (instant lookup) and a field inside
the record (so a record still makes sense on its own).

```json
{
  "ST001": {
    "student_id": "ST001",
    "name": "Amina Yusuf",
    "department": "Computer Science",
    "level": "200"
  }
}
```

### `data/scores.json`

Keyed by student ID, holding a **list** — one student can have many scores.

```json
{
  "ST001": [
    { "subject": "Mathematics", "score": 85 },
    { "subject": "Programming", "score": 91 }
  ]
}
```

The two files are separate on purpose: importing 500 scores can never corrupt a
student profile.

---

## CSV import

Header row with these three columns, in any order:

```csv
student_id,subject,score
ST001,Mathematics,85
ST001,Programming,91
```

Column names are case-insensitive and spaces are tolerated (`Student ID` →
`student_id`). Files exported from Excel as "CSV UTF-8" work.

**Try it:** option `4`, then `data/sample_scores.csv` (26 rows, all valid).
Then run it again with `data/sample_scores_messy.csv` to watch validation work:

```
Import finished: data/sample_scores_messy.csv
   Rows read     : 11
   Imported      : 3
   Rejected      : 8

   Rejected rows:
      - Row 3: student ST999 is not registered
      - Row 4: Score must be between 0 and 100 (you entered 250).
      - Row 5: Subject is required and cannot be blank.
      - Row 6: 'eighty' is not a number. Scores must be numeric.
      - Row 8: Score is required and cannot be blank.
      - Row 9: duplicate - ST001 already has Mathematics = 85
      - Row 11: Student ID is required and cannot be blank.
      - Row 12: duplicate - ST002 already has Statistics = 88
```

One bad row never stops the import. Valid rows save; every rejection is reported
with its **real line number** so you can open the file and fix it. Note that
row 7 (`ST006, statistics ,  71`) **imported successfully** — messy formatting
gets cleaned, not rejected.

---

## Validation rules

| Field | Rule |
|-------|------|
| Student ID | 1–3 letters then 3–6 digits (`ST001`, `S1002`). Stored upper case. |
| Name | 2+ characters. Letters, spaces, hyphens, apostrophes, periods. No digits. |
| Department | 2+ characters, letters and spaces. Stored Title Case. |
| Level | One of `100`, `200`, `300`, `400`, `500`. Stored as text. |
| Subject | 2+ characters, must contain a letter. Stored Title Case. |
| Score | A number 0–100. Whole numbers stored as `85`, decimals as `78.5`. |

**Duplicate student ID** → registration rejected.
**Duplicate score** (same student + same subject + same score) → rejected.
A student *can* have two Mathematics scores if the scores differ — that's a
resit, not a duplicate.

Departments and subjects are normalised to Title Case on the way in, so typing
`computer science` and `Computer Science` produces one department, not two.

---

## Grading scale

All grading policy lives in `GRADE_SCALE` at the top of
`services/analytics_service.py`. Change those four lines and every report
follows.

| Grade | Score | Points |
|-------|-------|--------|
| A | 70–100 | 5 |
| B | 60–69 | 4 |
| C | 50–59 | 3 |
| D | 45–49 | 2 |
| E | 40–44 | 1 |
| F | below 40 | 0 |

**Pass mark: 40.**

A student is flagged **at risk** if *either*:
- their average is below **45**, or
- they are failing **2 or more** subjects.

Two independent triggers, because they catch different problems. A low average
catches steady under-performance; a failure count catches the student who is
strong in most subjects but failing two badly. In the sample data `ST010`
averages 45.67 — *above* the threshold — yet is failing two subjects. An
average-only check would miss them entirely.

Both thresholds can be overridden at the prompt without editing code.

---

## The log file

`app.log` is written next to `main.py`, recording registrations, updates,
imports, rejected rows, missing files and report generation. Example lines
(the `CRITICAL` one appears only when a corrupt file is actually recovered):

```
2026-11-20 13:42:11 | INFO     | school.student_service | Registered student ST001 (Amina Yusuf, Computer Science, level 200).
2026-11-20 13:42:14 | WARNING  | school.score_service   | CSV row 4 rejected: Score must be between 0 and 100 (you entered 250).
2026-11-20 13:42:14 | CRITICAL | school.json_store      | students.json contained invalid JSON. Moved it to students.json.corrupt and started a fresh file.
```

Logs go to the **file only**, never the screen — otherwise they would scramble
the menu. What you see on screen is for you now; the log is the permanent record.

---

## Recovering from a broken data file

If a JSON file is hand-edited into something invalid, the app does **not**
silently wipe it. It renames the broken file to `students.json.corrupt`, starts
a fresh empty one, and writes a `CRITICAL` line to `app.log`. Your original data
is still there to repair.

Writes are also **atomic**: new data goes to a temporary file which is then
renamed over the real one, so a crash mid-save can never leave you with a
half-written database.
