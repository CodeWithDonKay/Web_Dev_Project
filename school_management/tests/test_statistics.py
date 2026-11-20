"""Tests for utils/statistics.py - the pure maths layer.

These tests need no database, no files and no setup at all: every one is a
hand-written list of numbers and an expected answer. That is the reward for
keeping the maths free of any domain knowledge, and it is why this file is the
easiest in the suite to read.

WHAT A TEST IS FOR
A test pins down behaviour you have decided on, so that a future change which
breaks it tells you immediately. The valuable tests here are not the happy
paths - they are the EDGE CASES: empty lists, single values, exact boundaries,
and zero spread. Those are where real bugs live.
"""

from __future__ import annotations

import unittest

from utils import statistics


class TestCentre(unittest.TestCase):
    """mean and median."""

    def test_mean_of_simple_values(self):
        self.assertEqual(statistics.mean([10, 20, 30]), 20.0)

    def test_mean_rounds_to_two_places(self):
        # 1/3 = 0.333... must not leak 17 decimal places into a report.
        self.assertEqual(statistics.mean([0, 0, 1]), 0.33)

    def test_mean_of_empty_list_is_none(self):
        # The single most important behaviour in this module: "no data" is
        # reported as None, never as 0, because 0 is a real average.
        self.assertIsNone(statistics.mean([]))

    def test_median_of_odd_count_is_the_middle_value(self):
        self.assertEqual(statistics.median([30, 10, 20]), 20)

    def test_median_of_even_count_averages_the_two_middles(self):
        self.assertEqual(statistics.median([10, 20, 30, 40]), 25.0)

    def test_median_sorts_before_choosing(self):
        # Proves we are not just taking the middle of the list as given.
        self.assertEqual(statistics.median([90, 10, 50]), 50)

    def test_median_resists_an_outlier_that_drags_the_mean(self):
        # The reason both measures exist. One terrible mark moves the mean by
        # 13 points and the median by 3.
        steady = [60, 62, 65, 68, 70]
        with_outlier = [60, 62, 65, 68, 5]
        self.assertEqual(statistics.mean(steady), 65.0)
        self.assertEqual(statistics.mean(with_outlier), 52.0)
        self.assertEqual(statistics.median(steady), 65)
        self.assertEqual(statistics.median(with_outlier), 62)

    def test_median_of_empty_list_is_none(self):
        self.assertIsNone(statistics.median([]))


class TestSpread(unittest.TestCase):
    """variance, stdev and range."""

    def test_sample_and_population_stdev_differ(self):
        # Sample divides by n-1 and is therefore always the larger number.
        # Pinning both down documents the choice rather than leaving it to
        # chance, and catches anyone "simplifying" the divisor later.
        values = [40, 50, 60, 70, 80]
        self.assertEqual(statistics.stdev(values, sample=True), 15.81)
        self.assertEqual(statistics.stdev(values, sample=False), 14.14)

    def test_stdev_of_identical_values_is_zero(self):
        self.assertEqual(statistics.stdev([50, 50, 50]), 0)

    def test_stdev_needs_at_least_two_values(self):
        # You cannot measure spread from one point, and n-1 would be a
        # division by zero.
        self.assertIsNone(statistics.stdev([50]))
        self.assertIsNone(statistics.stdev([]))

    def test_variance_matches_the_hand_calculation(self):
        # values [2, 4, 6]: mean 4, squared distances 4 + 0 + 4 = 8,
        # sample variance = 8 / (3-1) = 4.0
        self.assertEqual(statistics.variance([2, 4, 6]), 4.0)

    def test_range_is_highest_minus_lowest(self):
        self.assertEqual(statistics.value_range([45, 90, 60]), 45)
        self.assertIsNone(statistics.value_range([]))


class TestPosition(unittest.TestCase):
    """percentile, percentile_rank and z_score."""

    def setUp(self):
        self.values = [40, 50, 60, 70, 80]

    def test_percentile_landing_exactly_on_a_data_point(self):
        # rank = 0.25 * (5-1) = 1.0 -> exactly index 1
        self.assertEqual(statistics.percentile(self.values, 25), 50)

    def test_percentile_interpolates_between_two_points(self):
        # rank = 0.30 * 4 = 1.2 -> 20% of the way from 50 to 60
        self.assertEqual(statistics.percentile(self.values, 30), 52.0)

    def test_percentile_ends_map_to_first_and_last(self):
        # This is what multiplying by n-1 (rather than n) buys us.
        self.assertEqual(statistics.percentile(self.values, 0), 40)
        self.assertEqual(statistics.percentile(self.values, 100), 80)

    def test_percentile_50_equals_the_median(self):
        # Two independent code paths that must agree. If someone rewrites
        # either one, this test catches the disagreement.
        for sample in ([40, 50, 60, 70, 80], [10, 20, 30, 40]):
            with self.subTest(sample=sample):
                self.assertEqual(statistics.percentile(sample, 50),
                                 statistics.median(sample))

    def test_percentile_of_single_value(self):
        self.assertEqual(statistics.percentile([42], 90), 42)

    def test_percentile_rejects_out_of_range_points(self):
        # `assertRaises` as a context manager: the test passes only if the
        # code inside raises that exact exception type.
        with self.assertRaises(ValueError):
            statistics.percentile(self.values, 101)
        with self.assertRaises(ValueError):
            statistics.percentile(self.values, -1)

    def test_percentile_of_empty_list_is_none(self):
        self.assertIsNone(statistics.percentile([], 50))

    def test_quartiles(self):
        parts = statistics.quartiles(self.values)
        self.assertEqual(parts, {"q1": 50, "q2": 60, "q3": 70})

    def test_percentile_rank_counts_values_at_or_below(self):
        # 70 beats or matches 40, 50, 60, 70 -> 4 of 5 -> 80%
        self.assertEqual(statistics.percentile_rank(self.values, 70), 80.0)
        self.assertEqual(statistics.percentile_rank(self.values, 40), 20.0)

    def test_z_score_sign_and_scale(self):
        self.assertEqual(statistics.z_score(60, self.values), 0.0)   # the mean
        self.assertGreater(statistics.z_score(80, self.values), 0)   # above
        self.assertLess(statistics.z_score(40, self.values), 0)      # below

    def test_z_score_is_none_when_there_is_no_spread(self):
        # Everyone scored the same, so "distance from average in standard
        # deviations" is meaningless and the formula would divide by zero.
        self.assertIsNone(statistics.z_score(50, [50, 50, 50]))


class TestShape(unittest.TestCase):
    """frequency, histogram and summarize."""

    def test_frequency_counts_each_label(self):
        self.assertEqual(statistics.frequency(["A", "B", "A", "C", "A"]),
                         {"A": 3, "B": 1, "C": 1})

    def test_frequency_of_empty_list(self):
        self.assertEqual(statistics.frequency([]), {})

    def test_histogram_places_values_in_the_right_buckets(self):
        counts = statistics.histogram([0, 5, 12, 47, 95])
        self.assertEqual(counts["0-9"], 2)
        self.assertEqual(counts["10-19"], 1)
        self.assertEqual(counts["40-49"], 1)
        self.assertEqual(counts["90-100"], 1)

    def test_histogram_puts_a_perfect_score_in_the_last_bucket(self):
        # 100 // 10 == 10, which is past the end of the buckets. Without the
        # min() guard this would raise IndexError - a real bug this test pins.
        counts = statistics.histogram([100])
        self.assertEqual(counts["90-100"], 1)

    def test_histogram_keeps_empty_buckets(self):
        # A printed chart should have the same rows every time, even for
        # ranges nobody scored in.
        counts = statistics.histogram([55])
        self.assertEqual(len(counts), 10)
        self.assertEqual(counts["0-9"], 0)

    def test_histogram_respects_bucket_size(self):
        counts = statistics.histogram([10, 30], bucket_size=25)
        self.assertEqual(len(counts), 4)
        self.assertEqual(counts["0-24"], 1)
        self.assertEqual(counts["25-49"], 1)

    def test_summarize_reports_everything(self):
        summary = statistics.summarize([40, 50, 60, 70, 80])
        self.assertEqual(summary["count"], 5)
        self.assertEqual(summary["mean"], 60.0)
        self.assertEqual(summary["median"], 60)
        self.assertEqual(summary["minimum"], 40)
        self.assertEqual(summary["maximum"], 80)
        self.assertEqual(summary["range"], 40)

    def test_summarize_of_empty_list_is_honest(self):
        # count is 0 and truthful; every statistic is None. A caller can tell
        # "no data" apart from a real result without guessing.
        summary = statistics.summarize([])
        self.assertEqual(summary["count"], 0)
        self.assertIsNone(summary["mean"])
        self.assertIsNone(summary["stdev"])


if __name__ == "__main__":
    unittest.main()
