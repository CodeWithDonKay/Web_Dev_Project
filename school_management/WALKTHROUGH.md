# How This Project Was Built — A Step-by-Step Walkthrough

This document explains **how the CLI School Management System was built, in the
order it was built, why each decision was made, and how to defend those
decisions out loud.**

It assumes you know basic Python — variables, `if`, `for`, functions, lists and
dictionaries — and nothing else. Every other concept is explained where it
first appears.

Read it with the code open beside you. Each step names the file to look at.

---

## Contents

- [Part 0 — Reading the brief before writing code](#part-0--reading-the-brief-before-writing-code)
- [Part 1 — The one big idea: layers](#part-1--the-one-big-idea-layers)
- [Part 2 — Building it, file by file](#part-2--building-it-file-by-file)
- [Part 3 — The analysis layer, and the statistics behind it](#part-3--the-analysis-layer-and-the-statistics-behind-it)
- [Part 4 — Testing: the part that makes this professional](#part-4--testing-the-part-that-makes-this-professional)
- [Part 5 — Defending this in an interview](#part-5--defending-this-in-an-interview)
- [Part 6 — Concept glossary](#part-6--concept-glossary)
- [Part 7 — Try it yourself](#part-7--try-it-yourself)

---

## Part 0 — Reading the brief before writing code

Before a line was written, the brief became a checklist. This is the most
skipped and most valuable step in any project: you cannot build what you have
not pinned down.

| The brief says | Which means |
|---|---|
| "stores data in JSON files" | Two files: `students.json`, `scores.json`. No database. |
| "modular Python structure" | A fixed folder layout, given in the brief. |
| "validate all input" | Nothing reaches disk until it has passed a rule. |
| "log important actions" | A log file recording successes *and* failures. |
| "continue running in a loop" | A `while True:` menu that exits only on command. |
| "main.py should not contain all the business logic" | `main.py` collects input and prints; the work lives elsewhere. |
| "import scores from CSV" | Batch processing with per-row validation and reporting. |
| "generate simple summaries" | Aggregations using core Python only. |

Two principles from the brief shaped everything, and you will see both
referenced at the exact moments they changed a decision:

> **KISS** — Keep It Simple. Prefer the boring solution that works.
>
> **DRY** — Don't Repeat Yourself. Write it once, in a function.

**Two honest notes about the brief.**

1. Its example `students.json` has a record keyed `"S1001"` whose `student_id`
   field says `"ST001"` — the key and the field disagree. That looks like a
   typo. Since the entire design depends on finding a student by ID, this
   project always uses the ID as both key and field, and there is a test
   (`test_the_student_id_is_used_as_the_dictionary_key`) that pins it down.

2. The brief calls the folder structure "fixed". This project **extends** it —
   nothing was moved or removed, but three things were added:
   `utils/statistics.py`, `services/analytics_service.py` and `tests/`. The
   brief also says "the exact parameters, number of functions, and internal
   function breakdown are open to you", and every addition is justified in
   Part 5. If you are submitting this for a grade, be ready to say *why* each
   one exists — that is the point of this document.

---

## Part 1 — The one big idea: layers

If you remember nothing else, remember this.

The application is split into **layers**, and each layer may only talk to the
layer *below* it:

```
        ┌─────────────────────────────────────────────┐
        │  main.py                                    │  Talks to the human.
        │  menu, input(), print(), argparse           │  Knows nothing of JSON.
        └────────────────────┬────────────────────────┘
                             │ calls
                             ▼
        ┌─────────────────────────────────────────────┐
        │  services/                                  │  The rules of the school.
        │  student · score · report · analytics       │  Knows nothing of menus.
        └──────┬──────────────────────────┬───────────┘
               │ calls                    │ calls
               ▼                          ▼
   ┌───────────────────────┐   ┌──────────────────────────────┐
   │  storage/json_store   │   │  utils/                      │
   │  reads & writes files │   │  csv_loader · logger ·       │
   │                       │   │  statistics                  │
   └───────────────────────┘   └──────────────────────────────┘
```

**Why bother?** Four concrete payoffs:

1. **You always know where to look.** Score saved wrong? `score_service.py`.
   Not saving at all? `json_store.py`. Menu wrong? `main.py`. No hunting.

2. **You can change one layer without touching the others.** If the school buys
   a real database, you rewrite `json_store.py` and *nothing else changes* —
   because no other file ever knew JSON was involved.

3. **You cannot create tangled bugs.** `json_store.py` has no idea what a
   "score" is, so a bug in score logic cannot corrupt how files are written.

4. **It makes testing possible.** `utils/statistics.py` has no dependencies at
   all, so its 32 tests are one-liners. This is not a coincidence — see Part 4.

The term is **separation of concerns**. Each file has one concern.

### Why the files were built bottom-up

```
logger → json_store → services/__init__ → student_service → csv_loader
  → score_service → statistics → report_service → analytics_service
  → main.py → tests
```

You can only build something once the things it depends on exist.
`student_service` needs to save students, so `json_store` came first.
`json_store` needs to log, so `logger` came before that.

The bonus: at every stage you have something you can actually run, instead of
writing 2,000 lines and hoping.

---

## Part 2 — Building it, file by file

The code carries detailed comments, so this part covers the *decisions*. Open
each file as you go.

### Step 1 — Packages and the folder structure

A **module** is a single `.py` file. A **package** is a folder you can import
from.

```python
from services import student_service     # a module from a package
from utils.logger import get_logger      # a name from a module
```

Older Python needed an `__init__.py` in a folder before treating it as a
package. Since Python 3.3, folders without one still work — **namespace
packages**. That is why `services/` has one but `storage/` and `utils/` do not:
the brief's structure specifies exactly one, and Python is happy.

But `services/__init__.py` is not a formality here — it has a real job (Step 4).

When you run `python3 main.py`, Python adds **the folder containing `main.py`**
to its import path, which is why its siblings `services/`, `storage/` and
`utils/` are findable — and why you must `cd school_management` first.

### Step 2 — `utils/logger.py`: the app's memory

`print()` and logging are not the same thing:

| | `print()` | `logging` |
|---|---|---|
| For whom? | The user, *now* | You, debugging *next week* |
| Goes where? | The screen | `app.log` |
| Survives? | No | Yes |
| Severity levels? | No | INFO / WARNING / ERROR / CRITICAL |

We use both. A rejected CSV row gets a friendly `print()` *and* a `WARNING` in
the log with its row number.

Three details worth understanding:

**Paths built from `__file__`.** `Path(__file__).resolve().parent.parent` walks
from this file up to the project root. A plain relative path like `"app.log"`
resolves against *the folder you ran the command from*, so running the app from
your home directory would scatter log files around. Anchoring to `__file__`
makes the location predictable.

**The duplicate-handler bug.** `get_logger()` is called by every module.
Without the `if root.handlers: return root` guard, each call would attach
*another* file handler and every message would be written twice, then three
times, then four. This bites everybody once.

**No console handler, on purpose.** If there were one, log lines would print to
the screen and scramble the menu.

### Step 3 — `storage/json_store.py`: the only file that touches the disk

**Why a dictionary and not a list?** Compare finding a student:

```python
student = students["ST001"]                 # instant, at any size

for s in students:                          # must scan until found
    if s["student_id"] == "ST001": ...
```

With 10 students the difference is invisible. With 10,000 it is the difference
between instant and sluggish.

**What "atomic write" means, and why it matters.** Opening a file in `"w"` mode
empties it *immediately*:

```
Time 0:  students.json has 10 students     ← safe
Time 1:  open(..., "w")   → file is EMPTY  ← ⚠ danger
Time 2:  writing...       → half-written   ← ⚠ danger
Time 3:  done             → 11 students    ← safe
```

A crash during steps 1–2 means your data is not corrupted — it is *gone*. So:

```python
with open(temp_path, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
os.replace(temp_path, path)          # ← atomic
```

`os.replace()` cannot be interrupted halfway. At any instant the real filename
points at either the complete old file or the complete new one.

**A broken file is preserved, not overwritten.** Three choices when
`students.json` contains invalid JSON:

- *Crash* — the app becomes unusable.
- *Silently return `{}`* — works, but the next save destroys any chance of
  recovery. The worst option.
- *What we do* — rename to `students.json.corrupt`, start fresh, log `CRITICAL`.

The app keeps working *and* the data is recoverable. Losing data silently is
far worse than failing loudly.

**The configurable data folder.** The simplest version hard-wired the paths at
import time. That broke the moment we wanted tests: a test registering a
student would write to the real `students.json`. So the paths are now resolved
*when needed*, with two ways to redirect them — `set_data_dir()` and
`SCHOOL_DATA_DIR`. This is called making a dependency **injectable**, and it is
the single change that made the whole test suite possible. Nothing else in the
project had to change; every module still just calls `load_students()`.

### Step 4 — `services/__init__.py`: how errors travel

The decision made before any business logic: **when a function rejects
something, how does it tell the caller?**

```python
# Option A - return a flag
ok, message = register_student(...)
if not ok: print(message)           # every caller must remember

# Option B - raise an exception  ← what we do
raise ValidationError("Level must be one of: 100, 200, ...")
```

An exception **cannot be ignored**. It travels up until something catches it.
The payoff is in `main.py`: one `try/except` for the entire application instead
of an `if not ok:` after every call.

The hierarchy:

```
Exception
└── SchoolError              "our app deliberately rejected something"
    ├── ValidationError      the input broke a rule
    ├── NotFoundError        we looked, it isn't there
    └── DuplicateError       it already exists
```

Inheritance means a `ValidationError` **is a** `SchoolError`, so a caller
chooses how specific to be. Catching `SchoolError` catches the family in one
line — and critically does **not** catch a `TypeError` or `KeyError`, which
mean *we* wrote a bug. A bare `except:` would hide real bugs behind a friendly
message, one of the most common ways beginners make code undebuggable.

**Normalisation.** `clean_text("  amina   yusuf ")` → `"amina yusuf"`. One
line does it:

```python
" ".join(str(value).split())
```

`.split()` with no argument breaks on *any* run of whitespace and discards
empties; `" ".join()` reassembles with single spaces. It trims the ends *and*
collapses doubles in the middle, together.

`require_text()` goes further: it cleans, raises if nothing is left, and
**returns the cleaned value** — so a caller cannot validate and then forget to
use the clean form.

### Step 5 — `services/student_service.py`

**Rules as named constants at the top**, not magic values buried in functions.
Levels are **strings** (`"200"`, not `200`) because the brief's file is — and
`"200" == 200` is `False`, which would make a filter silently return nothing.

**Regex, read piece by piece:**

```
^[A-Z]{1,3}[0-9]{3,6}$
│  │    │      │     └── $  end of text
│  │    │      └──────── 3 to 6 digits
│  │    └─────────────── 1 to 3 capital letters
│  └──────────────────── the set "any capital A–Z"
└─────────────────────── ^  start of text
```

The `^` and `$` **anchors** matter enormously: without them `"junk ST001 junk"`
would pass.

**Four small validators instead of one big one**, because each is readable in
five seconds, `update_student` can reuse exactly the ones it needs, and each
gives a precise message naming the wrong field.

**Normalising on the way IN.** `department.title()` looks cosmetic. It is not —
if one record says `computer science` and another `Computer Science`, Python
treats them as different strings and filtering returns half your students. You
can see it in the real data: ST003 was registered by typing lower case, and
`students.json` stores `"Computer Science"`.

**The five-step order in `register_student` — memorise it:**

```python
record = build_student_record(...)        # 1. VALIDATE
if record["student_id"] in students:      # 2. CHECK duplicates
    raise DuplicateError(...)
students[record["student_id"]] = record   # 3. MUTATE in memory
json_store.save_students(students)        # 4. PERSIST
log.info(...)                             # 5. LOG
```

Validating first means a rejected registration leaves the database exactly as
it was. There is a test for precisely this
(`test_a_rejected_registration_saves_nothing`).

**`find_student` vs `get_student`.** Two functions for one lookup is not
duplication — they express different *intentions*. `find_student` returns
`None` when "missing" is a normal answer; `get_student` raises when the student
must exist. Having both means callers never write `if student is None: raise`
repeatedly.

**`update_student` and the protective copy.** The brief: *"must not wipe the
record and recreate it blindly."* So:

```python
updated = dict(students[clean_id])    # ← a copy
```

If we edited the original and validation failed on the *third* field, the
record would be left half-changed. Working on a copy and committing at the end
makes the update **all-or-nothing**.

**`student_id` cannot be changed** because it is the dictionary key *and* every
score is filed under it. Changing it is a rename (move the record, relocate all
scores), not an update. KISS: forbid it with a clear message rather than
half-implement it.

### Step 6 — `utils/csv_loader.py`

`csv.DictReader` returns each row as a dict keyed by the headers. The
alternative, `csv.reader`, gives lists addressed by number (`row[0]`) — fragile,
because reordering columns in the file would silently load scores into the
subject field.

**Everything comes back as a string.** `{"score": "85"}`, not `85`. A CSV is
plain text; converting to numbers is validation, so `score_service` does it.

**Two real-world details:**

- `encoding="utf-8-sig"` strips the invisible **BOM** Excel writes at the start
  of CSV files. Without it your first header becomes `"﻿student_id"` and
  every lookup fails for no visible reason. There is a test for it.
- Headers are tidied once at the door (`" Student ID "` → `student_id`), so the
  rest of the app can rely on exact names.

**It raises built-in exceptions**, not our `SchoolError` types, so `utils` stays
independent of `services`. `score_service` translates them — that translation
belongs to the layer that owns the *meaning*, not the one that owns the *file*.

### Step 7 — `services/score_service.py`

**A one-way dependency.** `score_service` → `student_service` → `json_store`.
One-way is the key word: if `student_service` imported `score_service` back,
Python would hit a **circular import** (file A pauses to load B, which pauses
to load A, which is not finished) and the app would crash on startup.

**Our definition of a duplicate:** same student + same subject + **same score**.
We deliberately allow a second Mathematics entry with a *different* score,
because a resit is legitimate. An identical triple is almost always the same
CSV imported twice. There is a test for both halves of that rule.

**`setdefault`** means "give me the list at this key, creating an empty one if
new". Importantly `entries` is a **live reference** into the dictionary, which
is what makes within-file duplicate detection work in the loop below.

**The import pipeline — two decisions drive everything:**

*One bad row must not stop the import.* Each row gets its own `try/except`; a
failure records a reason and `continue` moves on. This is **fault tolerance** —
process what you can, report the rest precisely. `enumerate(rows, start=2)`
because line 1 is the header, so rejection messages carry the *real* line
number a tutor can jump to.

*Save once, at the end.* Writing per row would be hundreds of times slower and
would leave data half-imported if the program died. We build the complete
picture in memory and commit it in one atomic write.

And it **returns a summary rather than printing one** — so `main.py` decides
how to display it, and the same function could serve a web page tomorrow.

### Step 8 — `services/report_service.py`

**The `compute` / `format_*` split.** A number is reusable; a sentence is not.
`subject_average()` returning `67.67` can feed a ranking, a chart or a CSV
export. Returning `"The average is 67.67"` would make printing the only
possible use. Separating calculation from presentation is one of the most
useful habits in software.

**`filter_scores` is the join.** `scores.json` only knows a student ID, so
filtering by *department* needs a lookup into `students.json`:

```python
students_by_id = {s["student_id"]: s for s in student_service.list_students()}
```

A **dictionary comprehension** building the lookup table once. With 50 students
and 500 scores, the naive approach does 25,000 comparisons; this does 500
instant lookups.

Several other reports are built on `filter_scores` rather than repeating the
awkward part — so a fix there fixes every report at once.

**Sorting by two things at once:**

```python
rows.sort(key=lambda row: (-row["average"], row["name"]))
```

A **`lambda`** is a small unnamed function. The key returns a **tuple**, and
Python compares tuples left to right — sorting by the first element and only
using the second to break ties. The minus flips the average into *descending*
order while the name stays ascending. Net effect: highest first, ties
alphabetical. That is the difference between a ranking you can trust and one
that shuffles each run.

Rank numbers are attached **after** sorting, or they would label the wrong rows.

**The N+1 reads fix.** `format_students` originally called `student_average()`
inside its loop — and that function re-reads `scores.json` every call, so
listing 50 students opened the same file 50 times. It now loads once and looks
up in memory. This is the classic "N+1" mistake and worth being able to spot.

### Step 9 — `main.py`

**The rule:** `main.py` may draw the menu, read input, call **one** service
function, print, and loop. It may not validate a score, open a JSON file, or
calculate an average. The test: *you should be able to delete this file, write
a web interface instead, and change nothing in `services/`, `storage/` or
`utils/`.*

**Dispatch tables instead of if/elif chains:**

```python
MENU_ACTIONS = {"1": action_register_student, "2": action_update_student, ...}

action = MENU_ACTIONS.get(choice)      # .get() returns None for a bad key
if action is None: ...
action()                               # ← parentheses go here
```

Functions are ordinary values you can store in a dict. Note no parentheses in
the dictionary — we store the function, not its result. Adding a menu item is
one function plus one dictionary entry.

**One menu loop, used twice.** The main menu and the reports submenu are the
same algorithm (show options → read choice → look up → call → repeat), so
`run_menu()` is written once and called with different menus and tables. DRY
applied to control flow: a fix to the error handling applies to both menus.

**One place for error handling:**

```python
try:
    action()
except SchoolError as error:
    print(f"\n[!] {error}")              # a rule the user broke
except Exception as error:
    print("\n[!] Something went wrong. The details were written to app.log.")
    log.exception(...)                   # a bug in OUR code — full traceback
```

The two cases are handled **differently**, which is the important part. A bug is
never silently reported as user error. Because of this, the individual
`action_*` functions contain no error handling at all — they are three lines:
gather input, call one service, print.

**Wrapping `input()`** handles `EOFError` (Ctrl+D, or input piped from a file),
which would otherwise crash the app with a traceback at the end of an automated
run.

**`if __name__ == "__main__":`** means "only start the menu when run directly,
not when imported". Without it, importing `main.py` to test one function would
launch the whole interactive menu. (It is also why log lines from this file say
`school.__main__` — same rule, since we pass `__name__` to `get_logger`.)

**`argparse`** gives `--help`, `--version` and `--data-dir` for free. Writing
that by hand from `sys.argv` is a classic trap. Note there is deliberately no
`--log-file`: logging is configured at *import time*, before any argument could
be read, so that one is an environment variable. A real example of import-time
side effects constraining a design.

---

## Part 3 — The analysis layer, and the statistics behind it

This is what turns the project from a record-keeper into something that answers
questions.

### `utils/statistics.py` — pure maths, zero domain knowledge

This module does not know what a student is. You could copy it into a weather
app unchanged. That independence is why its tests are one-liners.

**Every function returns `None` for no data, never `0`.** This is the most
important decision in the file. "No scores recorded" and "an average of zero"
are completely different facts. Returning 0 for the first would make a student
with no marks look like a failing student and would corrupt every ranking.
`None` forces each caller to decide what to display — and makes
divide-by-zero impossible.

**Mean vs median, and why both are reported.**

```
Class A: [60, 62, 65, 68, 70]   mean 65.0   median 65
Class B: [60, 62, 65, 68,  5]   mean 52.0   median 62
```

One terrible mark drags Class B's mean down 13 points and makes the class look
far weaker than it is. The median barely moves, because it cares about position
not magnitude. **When mean and median diverge, outliers are distorting the
picture** — and that is itself a finding. You can see it live in the sample
data: ST010's mean is 45.67 but their median is 35.00, because one good Physics
mark is propping up two failures.

**Standard deviation, and the `n-1` question.** Variance is the average squared
distance from the mean; standard deviation is its square root (which brings the
unit back into plain marks).

- `sample=True` divides by **n-1**. Use it when your numbers are a *sample* of
  a larger population. Dividing by the smaller number makes the result slightly
  larger, correcting a known bias: a sample sits closer to its own mean than to
  the true population mean, so the naive formula under-estimates spread. This is
  **Bessel's correction**.
- `sample=False` divides by **n**. Use it when your numbers *are* the whole
  population.

For "the spread of marks in this exam", the scores *are* the population, so
`sample=False` is arguably more correct. We default to `True` because most tools
do and the difference is tiny at reasonable n. **The point is that the choice is
visible and documented rather than accidental** — and both are pinned by tests.

How to read it: mean 65 with stdev 4 means tightly bunched (most scored 61–69);
mean 65 with stdev 20 means strong and weak students mixed together. That is
genuinely actionable — a high stdev means the class is splitting, which calls
for a different response than a uniformly low mean.

**Percentiles and linear interpolation.** A percentile often falls *between*
two data points, so we have to decide what to do:

```
ordered = [40, 50, 60, 70, 80]
p=30 →  rank = 0.30 * (5-1) = 1.2      between index 1 and 2
        result = 50 + 0.2 * (60 - 50) = 52.0
```

Multiplying by `n-1` rather than `n` maps p=0 to the first element and p=100 to
the last, which is what NumPy and most spreadsheets do by default. **Several
conventions exist and give different answers** — this is a place where "the"
percentile does not exist, so saying which method you used matters more than
which you picked.

**Z-scores, and why they beat raw marks.** A z-score says how many standard
deviations a value sits from the mean.

Scoring 70 in a brutal exam where the class averaged 50 is a far better
performance than scoring 70 in an easy one where the class averaged 75. The
z-score removes the difficulty of the paper and leaves only "how did this
student do relative to everyone who sat the same paper" — which is exactly what
you need to compare a student's Physics result against their Mathematics result.

It returns `None` when the standard deviation is 0 (everyone scored
identically), because then the measure is meaningless and the formula would
divide by zero.

### `services/analytics_service.py` — academic meaning

Notice the division of labour: `statistics.py` knows how to compute a standard
deviation but has never heard of a pass mark. `analytics_service` knows that 40
is a pass but cannot compute a standard deviation. Neither could do the other's
job, and that is why both are easy to read and test.

**All policy in one constant.** `GRADE_SCALE` is a tuple of
`(letter, minimum, points)`. `grade_for()` walks down it and returns the first
band the score reaches:

```python
for letter, minimum, _points in GRADE_SCALE:
    if score >= minimum:
        return letter
```

This replaces the if/elif chain most people write first. Same logic — but the
*policy now lives in data*, so it can be changed, printed or tested without
touching the function. A school that grades differently edits four lines.

**Grade boundaries are the most likely bug in any grading system.** Is 70 an A
or a B? Off-by-one errors here are invisible in normal use and matter
enormously to the student on the wrong side of the line. So every boundary —
on it and one mark below — is pinned by a test.

**GPA is not the same as a mean score**, and the difference is instructive.
Scores of 69 and 70 are one mark apart but sit in different bands, contributing
4 and 5 points. A GPA rewards *crossing boundaries* rather than raw marks,
which is how degree classifications actually work. Also tested.

**Subject difficulty ranking.** "Hardest" is defined as the lowest mean. That
is a judgement call worth defending out loud: a low mean could mean a hard
paper, weak teaching, or a demanding marker — **this report cannot tell those
apart and should not pretend to.** What it does is point a head of department at
the subject worth investigating first.

Which is why stdev is reported beside the mean:

```
low mean + LOW stdev   → the whole class struggled; likely the paper
low mean + HIGH stdev  → the class split in two; likely the teaching
                         or missing prerequisites
```

**At-risk detection — two independent triggers.** A student is flagged if
*either* their average is below 45, **or** they are failing 2+ subjects.

Why two? Because they catch different problems. A low average catches steady
under-performance. A failure count catches the student who is strong in most
subjects but failing two badly enough to be held back. The sample data proves
all three cases exist:

```
ST008  average 44.60, 2 failures  → BOTH triggers
ST009  average 44.67, 1 failure   → average trigger only
ST010  average 45.67, 2 failures  → failure trigger only
                ↑
       ABOVE the threshold — an average-only check would have
       missed this student entirely
```

**The most important part of that function is the `reasons` list.** A report
saying "ST010 is at risk" is nearly useless — a tutor cannot act on it. One
saying "failing 2 subject(s): Mathematics, Statistics" tells them exactly what
to do next. **Making the reasoning part of the output, not just the verdict, is
what turns a number into something a human can use.**

Students with no scores are **excluded**. We have no evidence about them, and
an absence of data is not evidence of failure — the same principle as returning
`None` instead of `0`. There is a test for it.

**Per-student standing** compares each subject against *that subject's own*
cohort, which surfaces something an overall average hides completely:

```
Yusuf Ibrahim (ST010)  —  average 45.67, median 35.00, z-score -1.03

SUBJECT     | SCORE | GRADE | SUBJ MEAN | VS MEAN | PERCENTILE | RESULT
Mathematics | 30    | F     | 59.25     | -29.25  | 12.50      | FAIL
Physics     | 72    | A     | 66.00     |  +6.00  | 60.00      | pass
Statistics  | 35    | F     | 57.40     | -22.40  | 20.00      | FAIL
```

One subject above cohort average, two far below. The overall average of 45.67
tells you none of that.

**Bar charts in plain text.** About ten lines, scaling the longest bar to the
available width:

```
A | ####################################  6
B | ###################                   3
```

A chart like this makes a distribution instantly readable in a way a column of
numbers never is. A count of 1 is never rounded down to an empty bar — there is
a test for that too.

---

## Part 4 — Testing: the part that makes this professional

**134 tests, running in about 0.3 seconds:**

```bash
python3 -m unittest discover -s tests -t .
```

This is the single biggest thing separating a student project from
production code, and it is the first thing a good interviewer will look for.

### Why `unittest` and not `pytest`?

`pytest` has nicer syntax but is a third-party package. `unittest` ships with
Python, so this suite runs on any machine with Python and nothing else — which
matters for a project whose whole premise is "standard library only".

### The hard problem: tests must not touch real data

A test that registers a student has to write `students.json` somewhere. If it
wrote the real one, running the tests would destroy the submitted data — and
worse, tests would pass or fail depending on what happened to be in that file.
A test that depends on leftover state is a **flaky test**, and it is worse than
no test, because it teaches you to ignore failures.

The solution is in `tests/support.py`:

```python
def setUp(self):
    self._temp_dir = tempfile.TemporaryDirectory()
    json_store.set_data_dir(self._temp_dir.name)

def tearDown(self):
    json_store.reset_data_dir()
    self._temp_dir.cleanup()
```

`setUp` runs before **every** test method and `tearDown` after — including when
a test fails or raises. So each test starts from a guaranteed empty database and
cannot see what any other test did. Tests become **independent** and
**repeatable**: they pass in any order, individually or together, every time.

This only works because `json_store` resolves its folder when needed rather
than at import. **That design seam exists precisely so this file can exist.**

The same trick handles logging: `tests/__init__.py` sets `SCHOOL_LOG_FILE` to a
temporary path. It has to be in the package `__init__` because Python imports
that before any module inside it, making it the earliest point we can run code
— before the test modules import the app and trigger logging setup. Verified by
counting `app.log` before and after a full test run: unchanged, because every
test log line went to the temporary file instead.

### What is actually worth testing

Not the happy paths — the **edge cases**, because that is where bugs live:

| Test | What it protects |
|---|---|
| `test_mean_of_empty_list_is_none` | "no data" never reported as 0 |
| `test_sample_and_population_stdev_differ` | the n-1 choice stays deliberate |
| `test_histogram_puts_a_perfect_score_in_the_last_bucket` | 100 would otherwise raise IndexError |
| `test_z_score_is_none_when_there_is_no_spread` | divide-by-zero |
| `test_percentile_50_equals_the_median` | two code paths must agree |
| `test_update_preserves_the_fields_it_was_not_asked_to_change` | the brief's explicit requirement |
| `test_a_rejected_registration_saves_nothing` | validate-before-mutate ordering |
| `test_names_with_hyphens_and_apostrophes_are_accepted` | stops someone over-tightening the regex |
| `test_the_same_subject_with_a_different_score_is_allowed` | resits are not duplicates |
| `test_importing_the_same_file_twice_imports_nothing` | the realistic accident |
| `test_an_excel_byte_order_mark_does_not_break_the_header` | a miserable bug to find live |
| `test_a_corrupt_file_is_preserved_not_overwritten` | data recovery |
| `test_every_grade_boundary` | off-by-one at band edges |
| `test_a_student_with_no_scores_is_not_flagged` | no evidence ≠ evidence of failure |
| `test_a_group_with_no_scores_sorts_last_not_as_zero` | never invent a fact |

### Two tests were wrong, not the code

Worth being honest about, because it is a genuinely useful lesson:

1. A fixture used names like `"Student Number1"`. `validate_name` rejects digits
   — correctly. **The fix was the fixture, not the validator.** If a test
   fixture cannot obey your own rules, weakening the rule to make the test pass
   is exactly backwards.

2. An at-risk fixture used scores of 85 and 30, then asserted the student would
   be flagged. Average 57.5 with one failure crosses neither threshold, so the
   app was right to not flag them. The fixture needed a third failing score.

Both cases are the test suite doing its job: forcing you to state what you
actually mean.

### `subTest`: many cases, one test method

```python
for score, expected in cases:
    with self.subTest(score=score):
        self.assertEqual(analytics_service.grade_for(score), expected)
```

Without `subTest`, the first failure stops the loop and hides the rest. With it,
every case is reported separately and the output names the exact input that
broke.

---

## Part 5 — Defending this in an interview

What you will be asked, and answers grounded in the actual code.

### "Walk me through the architecture."

> Four layers that only call downward. `main.py` handles the human — menu,
> input, printing, nothing else. `services/` holds the business rules.
> `storage/` is the only module that touches the disk. `utils/` holds things
> with no domain knowledge: CSV reading, logging, pure statistics.
>
> The test I apply is: could I delete `main.py`, write a web interface, and
> change nothing below it? Yes — because no service ever calls `input()` or
> `print()`, and no service knows the data is JSON.

### "Why did you add files the brief didn't ask for?"

> Three additions, each for a reason I can defend.
>
> `utils/statistics.py` — once I had median, standard deviation, percentiles
> and histograms, leaving that maths inside `report_service` meant one file
> doing two unrelated jobs. Pulling it out gave me a module with zero
> dependencies, which is why its 32 tests are one-liners.
>
> `services/analytics_service.py` — `report_service` was heading for 900 lines.
> The split is by *reason to change*: a new search filter touches
> `report_service`, a new academic metric touches `analytics_service`.
>
> `tests/` — I would rather defend adding tests than explain their absence.
>
> I didn't move or remove anything the brief specified, and the brief says the
> internal function breakdown is open to me.

### "How do you know it works?"

> 134 tests in about 0.3 seconds, covering every layer. More usefully: each one
> runs against a fresh temporary data folder, so they are independent and
> repeatable — no test can see another's data and the real database is never
> touched.
>
> That required a design change. `json_store` used to hard-wire its paths at
> import time; now it resolves them when needed, so a test can point it at a
> temp folder. I'd call that the most valuable refactor in the project, because
> code you cannot test is code you cannot safely change.

### "What was the hardest part?"

> The CSV import, because the requirement is subtle. The obvious implementation
> validates everything and fails the whole file on the first bad row — useless
> to a tutor with a 200-row spreadsheet and one typo.
>
> So each row gets its own `try/except`, failures record a reason and the loop
> continues, and the rejection message carries the *real* line number — which
> means `enumerate(rows, start=2)`, because row 1 is the header.
>
> The other half is that it saves **once**, at the end. Saving per row would be
> far slower and would leave the file half-imported if the process died.

### "Show me a bug you caught."

> Two. `format_students` called `student_average()` inside a loop, and that
> function re-reads `scores.json` every call — so listing 50 students parsed
> the same file 50 times. The classic N+1 reads problem. It now loads once and
> looks up in memory.
>
> And during testing, two of my test *expectations* were wrong rather than the
> code — a fixture using names with digits that the validator correctly
> rejected, and an at-risk fixture whose data didn't actually cross either
> threshold. I fixed the fixtures, not the rules. Weakening a validator to make
> a test pass is backwards.

### "Why `None` instead of `0` for an empty average?"

> Because "no scores recorded" and "averaged zero" are different facts.
> Returning 0 would make an unassessed student look like a failing one and
> would corrupt every ranking. `None` forces each caller to decide what to show
> — and it makes divide-by-zero impossible. The same principle is why at-risk
> detection excludes students with no scores: absence of evidence is not
> evidence of failure.

### "Explain the atomic write."

> Opening a file in `"w"` mode empties it immediately, so a crash mid-save
> loses everything — not corrupts, loses. I write to a `.tmp` file and then
> call `os.replace()`, which is atomic at the OS level. At any instant the real
> filename points at either the complete old file or the complete new one.
>
> Related: if a JSON file is already invalid, I rename it to `.corrupt` and
> start fresh rather than silently returning an empty dict — because the next
> save would otherwise destroy any chance of recovery.

### "Sample or population standard deviation?"

> Both are supported and the default is documented. Sample divides by n-1,
> which is Bessel's correction: a sample sits closer to its own mean than to
> the true population mean, so dividing by n under-estimates the spread.
>
> For "the spread of marks in this exam", the scores *are* the whole
> population, so `sample=False` is arguably more correct. I default to `True`
> because most tools do and the difference is negligible at reasonable n. The
> point is that it's a visible, tested choice rather than an accident.

### "What would you do differently / what's next?"

> Three things, honestly.
>
> First, `student_id` can't be edited. That's a deliberate KISS decision —
> it's the dict key and every score is filed under it, so changing it is a
> rename, not an update. But a real system needs that operation, and I'd build
> it as an explicit `rename_student` that moves both records in one transaction.
>
> Second, every read loads the whole file. Fine at this scale, wrong at 100,000
> students. The fix isn't caching, it's SQLite — and because `json_store` is the
> only module that touches the disk, that's a one-file change.
>
> Third, there's no concurrency control. Two people running this at once could
> lose a write. The atomic write prevents corruption, not a lost update.

### "What's the weakest part of this project?"

Have an honest answer ready — interviewers trust candidates who can critique
their own work:

> The subject difficulty ranking is the measure I'd defend most carefully. It
> defines "hardest" as the lowest mean, but a low mean could be a hard paper,
> weak teaching, or a strict marker, and the data cannot distinguish them. I
> report standard deviation alongside it so a reader can at least tell "everyone
> struggled" from "the class split", and I put that interpretation in the output
> itself. But it's a prompt for investigation, not a conclusion, and presenting
> it as more than that would be misleading.

---

## Part 6 — Concept glossary

| Concept | What it means | Where it appears |
|---|---|---|
| **Module / package** | One `.py` file / a folder you import from | everywhere |
| **Namespace package** | A package folder with no `__init__.py` (3.3+) | `storage/`, `utils/` |
| **Separation of concerns** | Each file has one job | the whole layout |
| **Single responsibility** | A function does one thing | `validate_level`, `mean` |
| **DRY** | Don't Repeat Yourself | `render_table`, `_group_performance`, `run_menu` |
| **KISS** | Keep It Simple | forbidding ID changes instead of building rename |
| **Dependency injection** | Pass a dependency in rather than hard-coding it | `set_data_dir()` |
| **Design seam** | A deliberate place where behaviour can be swapped | the data-folder override |
| **Circular import** | Two files importing each other — breaks | avoided by one-way deps |
| **Exception hierarchy** | Related errors sharing a parent | `ValidationError(SchoolError)` |
| **`raise ... from None`** | Hide the original error from the traceback | `validate_score` |
| **`with` block** | Guarantees a file is closed | every `open()` |
| **Atomic write** | Temp file + rename; crash-safe | `_write_json` |
| **`csv.DictReader`** | CSV rows as dicts keyed by header | `csv_loader` |
| **BOM / `utf-8-sig`** | The invisible character Excel adds | `csv_loader` |
| **Validation** | Checking data against rules before saving | every `validate_*` |
| **Normalisation** | Cleaning data into a consistent form | `.title()`, `clean_text` |
| **Regex anchors `^` `$`** | The match must span the whole string | `STUDENT_ID_PATTERN` |
| **List / dict / set comprehension** | Build a collection in one expression | `filter_students`, `students_by_id`, `list_subjects` |
| **`lambda`** | A small unnamed function | every `key=` |
| **Tuple sort key** | Sort by one thing, break ties with another | `(-average, name)` |
| **`max(..., key=...)`** | The item with the biggest computed value | `top_student_in_subject` |
| **`enumerate(x, start=n)`** | Loop with a counter from `n` | CSV row numbers |
| **`dict.get(k, default)`** | Lookup that can't raise `KeyError` | `frequency` |
| **`dict.setdefault(k, [])`** | Get-or-create in one call | `score_service` |
| **Dispatch table** | Dict mapping input → function | `MENU_ACTIONS` |
| **Fault tolerance** | Keep going after a recoverable failure | the CSV loop |
| **Read-modify-write** | Load, change a copy, save | `update_student` |
| **N+1 reads** | Re-reading a source once per item | fixed in `format_students` |
| **Mean vs median** | Average vs middle; outlier sensitivity | `statistics` |
| **Variance / standard deviation** | Average squared distance / its root | `statistics` |
| **Bessel's correction (n-1)** | Removes sample bias in variance | `variance(sample=True)` |
| **Percentile / linear interpolation** | Value at a position; between two points | `percentile` |
| **Percentile rank** | What fraction a value beats | `percentile_rank` |
| **Z-score** | Distance from the mean in stdevs | `z_score` |
| **Histogram** | Counts grouped into ranges | `histogram` |
| **GPA vs mean** | Rewards crossing bands, not raw marks | `grade_point_average` |
| **Unit test** | Checks one behaviour in isolation | all of `tests/` |
| **Fixture** | The setup a test needs | `tests/support.py` |
| **`setUp` / `tearDown`** | Run before / after each test | `ServiceTestCase` |
| **Test isolation** | No test can affect another | the temp folder |
| **Flaky test** | Passes or fails depending on leftover state | what we avoided |
| **`subTest`** | Many cases in one test, reported separately | boundary tests |
| **`from __future__ import annotations`** | Modern type hints on older Python | every new module |
| **`__file__` / `__name__`** | This file's path / `"__main__"` when run directly | paths, entry point |
| **Logging levels** | INFO / WARNING / ERROR / CRITICAL | `logger` |
| **Lazy `%` logging** | `log.info("x %s", y)`, not an f-string | every log call |
| **Leading `_`** | "Internal — don't use from outside" | `_read_json`, `_number` |

---

## Part 7 — Try it yourself

The best way to make this stick is to change something and watch what happens.

**Read before you write**

1. Open `data/students.json` and `data/scores.json`. Find ST010 in both and
   match them to what option 11 prints for that student.
2. Open `app.log` and trace one CSV import from start to finish.
3. Run the tests. Then break something on purpose — change `PASS_MARK` to 50 —
   and see which tests fail and why.

**Small changes**

4. Add `600` to `VALID_LEVELS` in `student_service.py` and register a 600-level
   student. Notice the menu prompt updates itself, because it is built from the
   same constant.
5. Change `GRADE_SCALE` to a 4-point scale. Every report follows automatically —
   that is what putting policy in data buys you.
6. Add a row to `data/sample_scores_messy.csv` with a score of `-10`. Import it
   and find your line number in both the screen output and `app.log`.

**Real features**

7. Add an `email` field to student records. You will need: a `validate_email`
   function, an entry in `build_student_record`, `EDITABLE_FIELDS`, the
   `validators` dict in `update_student`, and a prompt in `main.py`. **Tracing
   which files you had to touch is the real lesson** — notice `json_store.py`
   needs no changes at all, because it never knew what a field was.
8. Add a `mode()` function to `utils/statistics.py` (the most common value).
   Write its tests *first*, including the awkward case: what should it return
   when two values tie?
9. Add "export the ranking to CSV". Where does it belong? Writing a file is
   `utils` territory; deciding *what* to export is the reporting layer's job.
   Getting that split right is the whole point of this project.
10. Add a "delete a student" option. Think carefully: what happens to their
    scores in `scores.json`?

**Break it on purpose**

11. Edit `students.json` into invalid JSON and run the app. Find the `.corrupt`
    file and the `CRITICAL` line in `app.log`.
12. Delete `data/` entirely and run the app. It should rebuild and keep working.

---

## In one paragraph

The system is four layers that only talk downward: `main.py` handles the human,
`services/` holds the rules, `storage/` handles the disk, `utils/` provides
domain-free tools. Data is validated and normalised the moment it enters, so
everything downstream can trust it. Problems are raised as exceptions from a
small hierarchy, letting the whole app handle errors in one place. Files are
written atomically so a crash cannot destroy the database, and a broken file is
preserved rather than overwritten. The CSV import processes every row it can and
reports the rest by line number instead of giving up. The analysis layer turns
stored marks into answers — grades, pass rates, subject difficulty, at-risk
students and per-subject cohort comparisons — and reports its *reasoning*, not
just its verdicts. And 134 tests, each against its own temporary database, mean
all of it can be changed safely.
