"""Pure statistical functions. No knowledge of students, scores or files.

WHY THIS MODULE EXISTS
----------------------
`report_service` already had a tiny `_average()` helper. Once we started adding
median, standard deviation, percentiles and histograms, leaving that maths
mixed in with "find the top student in Physics" would have made both jobs
harder to read and impossible to test on its own.

So the maths moved here. This module knows nothing about the school. You could
copy it into a weather app and it would still work. That independence is the
whole point, and it has a very practical payoff: every function below can be
tested with a hand-written list of numbers, no JSON files, no student records,
no setup at all. Look at `tests/test_statistics.py` - the tests are one-liners.

THE "WHY NOT USE THE STDLIB `statistics` MODULE?" QUESTION
----------------------------------------------------------
Python ships with a `statistics` module that has `mean`, `median` and `stdev`.
It is a fair question, and the honest answer has two parts:

1. The brief asks for aggregations computed "using core Python only" as a
   learning exercise, so the arithmetic is written out deliberately.
2. The stdlib functions RAISE on an empty list. Our data genuinely contains
   students with no scores yet, so every call site would need wrapping in a
   try/except or a length check anyway. The functions here return `None`
   instead, which is the behaviour this application actually wants.

Points 1 and 2 are worth knowing apart. In a production system where nobody
asked you to show the arithmetic, `statistics.fmean` is the right call and
reimplementing it would be a mistake. Here, the exercise is the point - and the
empty-list behaviour is a real design choice, not an excuse.

WHY EVERY FUNCTION RETURNS `None` FOR NO DATA
---------------------------------------------
"No scores recorded" and "an average of zero" are completely different facts.
Returning 0 for the first one is a lie that would corrupt every ranking and
make a student with no marks look like a failing student. Returning `None`
forces each caller to decide what to display - and it makes the
divide-by-zero crash impossible.
"""

from __future__ import annotations

# `from __future__ import annotations` lets us write modern type hints like
# `list[float]` and `float | None` while still running on older Pythons.
# Without it, `float | None` would need Python 3.10 and `list[float]` would
# need 3.9. The import makes Python store annotations as plain text instead of
# evaluating them, so the newer syntax is just a string at runtime.

import math

Number = float  # a readability alias: "this is a score-like number"


# ---------------------------------------------------------------------------
# Centre: where is the middle of the data?
# ---------------------------------------------------------------------------
def mean(values: list[Number]) -> float | None:
    """The arithmetic average: add everything up, divide by how many.

        mean([10, 20, 30])  ->  20.0
        mean([])            ->  None

    The mean is the most familiar average, but it is easily dragged around by
    one extreme value - which is exactly why `median` exists below.
    """
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def median(values: list[Number]) -> float | None:
    """The middle value once the data is sorted.

        median([10, 20, 90])      ->  20     (the middle one)
        median([10, 20, 30, 40])  ->  25.0   (average of the two middles)

    WHY THE MEDIAN MATTERS HERE
    Compare these two classes:

        Class A scores: [60, 62, 65, 68, 70]   mean 65.0,  median 65
        Class B scores: [60, 62, 65, 68,  5]   mean 52.0,  median 62

    One terrible mark drags Class B's mean down by 13 points and makes the
    class look far weaker than it is. The median barely moves, because it only
    cares about position, not magnitude. Reporting both tells a tutor something
    neither number says alone: when mean and median diverge, a few outliers
    are distorting the picture.
    """
    if not values:
        return None

    ordered = sorted(values)
    count = len(ordered)
    middle = count // 2          # // is integer division: 5 // 2 == 2

    if count % 2 == 1:           # odd count -> one value sits exactly in the middle
        return ordered[middle]
    # Even count -> no single middle, so average the two either side of centre.
    return round((ordered[middle - 1] + ordered[middle]) / 2, 2)


# ---------------------------------------------------------------------------
# Spread: how scattered is the data?
# ---------------------------------------------------------------------------
def variance(values: list[Number], sample: bool = True) -> float | None:
    """The average squared distance from the mean.

    Variance is the building block of standard deviation. Read the formula as
    four steps:

        1. find the mean
        2. for each value, measure how far it is from the mean
        3. square each distance   (so negatives do not cancel positives out)
        4. average those squares

    THE `sample` ARGUMENT - AND WHY IT DIVIDES BY n-1
    This is the detail most people get wrong, so it is worth the paragraph.

      * `sample=True` (default) divides by n-1. Use this when your numbers are
        a *sample* drawn from some bigger population you cannot fully measure.
        Dividing by the smaller n-1 makes the answer slightly larger, which
        corrects a known bias: a sample is always a bit closer to its own mean
        than to the true population mean, so the naive formula under-estimates
        the real spread. The correction is called Bessel's correction.

      * `sample=False` divides by n. Use this when your numbers ARE the whole
        population - every value you care about, with nothing left outside.

    For "the spread of marks in this exam, for these students", the scores are
    the complete population, so `sample=False` is arguably more correct. We
    default to `True` because that is what most tools default to and because
    the difference is tiny once n is reasonably large. The important thing is
    that the choice is *visible and documented* rather than accidental.

    Returns None for fewer than 2 values, because you cannot measure spread
    from a single point - and because n-1 would be a division by zero.
    """
    if len(values) < 2:
        return None

    average = sum(values) / len(values)
    squared_distances = [(value - average) ** 2 for value in values]
    divisor = len(values) - 1 if sample else len(values)
    return round(sum(squared_distances) / divisor, 2)


def stdev(values: list[Number], sample: bool = True) -> float | None:
    """Standard deviation: the square root of the variance.

    Variance is in "squared marks", which is a meaningless unit. Taking the
    square root brings it back into plain marks, so the number is directly
    comparable with the scores themselves.

    HOW TO READ IT
        mean 65, stdev 4   -> tightly bunched; most students scored 61-69
        mean 65, stdev 20  -> wildly spread; strong and weak students mixed

    For a tutor this is genuinely actionable: a high standard deviation on one
    subject means the class is splitting into those who get it and those who
    do not, which calls for a different response than a uniformly low mean.
    """
    spread = variance(values, sample=sample)
    if spread is None:
        return None
    return round(math.sqrt(spread), 2)


def value_range(values: list[Number]) -> float | None:
    """Highest minus lowest. The crudest measure of spread, but easy to read."""
    if not values:
        return None
    return round(max(values) - min(values), 2)


# ---------------------------------------------------------------------------
# Position: where does one value sit relative to the rest?
# ---------------------------------------------------------------------------
def percentile(values: list[Number], point: float) -> float | None:
    """The value below which `point` percent of the data falls.

        percentile(scores, 50)  ->  the median
        percentile(scores, 25)  ->  Q1, the bottom quarter boundary
        percentile(scores, 75)  ->  Q3, the top quarter boundary

    THE METHOD: LINEAR INTERPOLATION
    A percentile often falls *between* two actual data points, so we have to
    decide what to do. Worked example with 5 sorted values and p=25:

        ordered = [40, 50, 60, 70, 80]
        rank    = (25/100) * (5 - 1) = 1.0        -> exactly index 1 -> 50

    And with p=30:

        rank    = (30/100) * (5 - 1) = 1.2        -> between index 1 and 2
        lower   = ordered[1] = 50
        upper   = ordered[2] = 60
        result  = 50 + 0.2 * (60 - 50) = 52.0     -> 20% of the way across

    Multiplying by `n - 1` rather than `n` maps p=0 onto the first element and
    p=100 onto the last, which is the method NumPy and most spreadsheets use
    by default. Several other conventions exist and give slightly different
    answers - this is a place where "the" percentile does not exist, so saying
    which method you used matters more than which one you picked.
    """
    if not values:
        return None
    if not 0 <= point <= 100:
        raise ValueError(f"Percentile must be between 0 and 100 (got {point}).")

    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]

    rank = (point / 100) * (len(ordered) - 1)
    lower_index = math.floor(rank)
    upper_index = math.ceil(rank)

    if lower_index == upper_index:          # landed exactly on a data point
        return ordered[lower_index]

    fraction = rank - lower_index
    lower, upper = ordered[lower_index], ordered[upper_index]
    return round(lower + fraction * (upper - lower), 2)


def quartiles(values: list[Number]) -> dict[str, float] | None:
    """Q1, Q2 (the median) and Q3 in one call - the shape of the distribution.

    Together these split the data into four equal-sized groups, which is a
    far richer summary than the mean alone. The gap between Q1 and Q3 (the
    "interquartile range") tells you where the middle half of the class sits
    while ignoring the extremes entirely.
    """
    if not values:
        return None
    return {
        "q1": percentile(values, 25),
        "q2": percentile(values, 50),
        "q3": percentile(values, 75),
    }


def percentile_rank(values: list[Number], target: Number) -> float | None:
    """What percentage of `values` the `target` beats or equals.

        percentile_rank([40, 50, 60, 70, 80], 70)  ->  80.0

    This is the inverse of `percentile` and it answers a question students
    actually ask: "where do I come in the class?" A rank of 80 means the
    student did at least as well as 80% of the recorded marks.
    """
    if not values:
        return None
    at_or_below = sum(1 for value in values if value <= target)
    return round((at_or_below / len(values)) * 100, 2)


def z_score(value: Number, values: list[Number]) -> float | None:
    """How many standard deviations `value` sits from the mean.

        z = 0     exactly average
        z = +1.5  one and a half standard deviations ABOVE average
        z = -2.0  two standard deviations BELOW average

    WHY THIS IS USEFUL
    Raw marks are not comparable across subjects. Scoring 70 in a brutal exam
    where the class averaged 50 is a far better performance than scoring 70 in
    an easy one where the class averaged 75. The z-score removes the
    difficulty of the paper and leaves only "how did this student do relative
    to everyone who sat the same paper" - which is what you want when
    comparing a student's Physics result against their Mathematics result.

    Returns None when the standard deviation is 0 (everyone scored
    identically), because then "distance from average in standard deviations"
    has no meaning and the formula would divide by zero.
    """
    average = mean(values)
    spread = stdev(values)
    if average is None or spread is None or spread == 0:
        return None
    return round((value - average) / spread, 2)


# ---------------------------------------------------------------------------
# Shape: how are the values spread across ranges?
# ---------------------------------------------------------------------------
def frequency(labels: list[str]) -> dict[str, int]:
    """Count how many times each label appears.

        frequency(["A", "B", "A"])  ->  {"A": 2, "B": 1}

    `.get(label, 0)` returns the running count, or 0 the first time we meet a
    label. That default is what prevents a KeyError on the first occurrence;
    it is the standard Python counting idiom.

    (`collections.Counter` does exactly this in one line and is what you would
    reach for in production. It is written out here because counting into a
    dictionary is a pattern worth being able to write from memory.)
    """
    counts: dict[str, int] = {}
    for label in labels:
        counts[label] = counts.get(label, 0) + 1
    return counts


def histogram(values: list[Number], bucket_size: int = 10,
              maximum: int = 100) -> dict[str, int]:
    """Group values into fixed-width buckets and count each one.

        histogram([5, 12, 15, 95], bucket_size=10)
            ->  {"0-9": 1, "10-19": 2, ..., "90-100": 1}

    HOW A VALUE FINDS ITS BUCKET
        index = int(value // bucket_size)

    `//` is floor division, so 47 // 10 == 4 - the fifth bucket, "40-49". That
    one line replaces a long if/elif chain and keeps working if you change the
    bucket size.

    The `min(...)` guard handles the top edge: a perfect score of 100 would
    otherwise compute index 10 and fall outside the buckets, so the last
    bucket is labelled "90-100" and absorbs it.

    Every bucket is present even when empty, so a printed chart keeps the same
    rows every time instead of silently dropping the ranges nobody scored in.
    """
    bucket_count = maximum // bucket_size
    counts: dict[str, int] = {}

    for index in range(bucket_count):
        low = index * bucket_size
        high = low + bucket_size - 1
        if index == bucket_count - 1:
            high = maximum          # the final bucket stretches to include 100
        counts[f"{low}-{high}"] = 0

    labels = list(counts.keys())
    for value in values:
        index = min(int(value // bucket_size), bucket_count - 1)
        counts[labels[index]] += 1

    return counts


# ---------------------------------------------------------------------------
# One call for everything
# ---------------------------------------------------------------------------
def summarize(values: list[Number]) -> dict[str, float | int | None]:
    """Every statistic above, computed in one call.

    Returned as a dictionary of plain numbers - deliberately NOT a formatted
    string. A number can be fed into a ranking, a chart or a CSV export; a
    sentence can only be printed. Keeping calculation separate from
    presentation is what makes this reusable, and it is why the `format_*`
    functions live in the service layer instead of here.

    `count` is always present and truthful, so a caller can distinguish
    "no data" (count 0, everything else None) from a real result.
    """
    if not values:
        return {
            "count": 0, "mean": None, "median": None, "stdev": None,
            "minimum": None, "maximum": None, "range": None,
            "q1": None, "q3": None,
        }

    parts = quartiles(values)
    return {
        "count": len(values),
        "mean": mean(values),
        "median": median(values),
        "stdev": stdev(values),
        "minimum": min(values),
        "maximum": max(values),
        "range": value_range(values),
        "q1": parts["q1"],
        "q3": parts["q3"],
    }
