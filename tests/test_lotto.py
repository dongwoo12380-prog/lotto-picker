"""핵심 로직 단위 테스트 (네트워크 불필요).

실행:  python -m unittest discover -s tests -v
"""

from __future__ import annotations

import random
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lotto_picker.analysis import (  # noqa: E402
    ac_value,
    analyze,
    band_index,
    bands_of,
    consecutive_pairs,
    odd_count,
    rank_of,
    section_index,
    section_spread,
)
from lotto_picker.backtest import run_backtest  # noqa: E402
from lotto_picker.data import Draw, draw_date_of, latest_expected_draw_no  # noqa: E402
from lotto_picker.recommend import Filters, Recommender, STRATEGIES  # noqa: E402


def make_draws(count: int, seed: int = 0) -> list[Draw]:
    rng = random.Random(seed)
    out = []
    for i in range(1, count + 1):
        nums = tuple(sorted(rng.sample(range(1, 46), 6)))
        bonus = rng.choice([n for n in range(1, 46) if n not in nums])
        out.append(Draw(i, draw_date_of(i), nums, bonus))
    return out


class TestCombinationMetrics(unittest.TestCase):
    def test_odd_count(self):
        self.assertEqual(odd_count((1, 3, 5, 7, 9, 11)), 6)
        self.assertEqual(odd_count((2, 4, 6, 8, 10, 12)), 0)
        self.assertEqual(odd_count((1, 2, 3, 4, 5, 6)), 3)

    def test_consecutive_pairs(self):
        self.assertEqual(consecutive_pairs((1, 2, 3, 10, 20, 30)), 2)
        self.assertEqual(consecutive_pairs((1, 5, 9, 13, 20, 40)), 0)
        self.assertEqual(consecutive_pairs((1, 2, 3, 4, 5, 6)), 5)

    def test_ac_value(self):
        # 완전 등차 조합은 AC 최소값 0
        self.assertEqual(ac_value((1, 2, 3, 4, 5, 6)), 0)
        # 서로 다른 차이가 15개면 AC 최대값 10
        self.assertLessEqual(ac_value((3, 8, 15, 22, 34, 41)), 10)
        self.assertGreaterEqual(ac_value((3, 8, 15, 22, 34, 41)), 0)

    def test_sections(self):
        self.assertEqual(section_index(1), 0)
        self.assertEqual(section_index(10), 0)
        self.assertEqual(section_index(11), 1)
        self.assertEqual(section_index(45), 4)
        self.assertEqual(section_spread((1, 2, 11, 21, 31, 41)), 5)
        self.assertEqual(section_spread((1, 2, 3, 4, 5, 6)), 1)
        with self.assertRaises(ValueError):
            section_index(46)


class TestRank(unittest.TestCase):
    def setUp(self):
        self.draw = Draw(1, date(2002, 12, 7), (10, 23, 29, 33, 37, 40), 16)

    def test_ranks(self):
        cases = [
            ((10, 23, 29, 33, 37, 40), 1),
            ((10, 23, 29, 33, 37, 16), 2),
            ((10, 23, 29, 33, 37, 1), 3),
            ((10, 23, 29, 33, 1, 2), 4),
            ((10, 23, 29, 1, 2, 3), 5),
            ((10, 23, 1, 2, 3, 4), 0),
            ((1, 2, 3, 4, 5, 6), 0),
        ]
        for picked, expected in cases:
            with self.subTest(picked=picked):
                self.assertEqual(rank_of(picked, self.draw), expected)


class TestDrawSchedule(unittest.TestCase):
    def test_draw_dates(self):
        self.assertEqual(draw_date_of(1), date(2002, 12, 7))
        self.assertEqual(draw_date_of(2), date(2002, 12, 14))
        # 모든 추첨일은 토요일
        for no in (1, 100, 500, 1000, 1235):
            self.assertEqual(draw_date_of(no).weekday(), 5)

    def test_latest_expected_is_positive(self):
        self.assertGreaterEqual(latest_expected_draw_no(), 1)


class TestAnalysis(unittest.TestCase):
    def setUp(self):
        self.draws = make_draws(300, seed=1)
        self.st = analyze(self.draws, recent_n=50)

    def test_totals(self):
        self.assertEqual(self.st.total_draws, 300)
        self.assertEqual(self.st.recent_n, 50)
        self.assertEqual(sum(self.st.freq_all.values()), 300 * 6)
        self.assertEqual(sum(self.st.freq_recent.values()), 50 * 6)

    def test_all_numbers_present(self):
        self.assertEqual(len(self.st.freq_all), 45)
        self.assertEqual(len(self.st.gaps), 45)

    def test_recent_n_clamped(self):
        st = analyze(self.draws, recent_n=99999)
        self.assertEqual(st.recent_n, 300)

    def test_sum_range_ordering(self):
        lo50, hi50 = self.st.sum_range(0.50)
        lo80, hi80 = self.st.sum_range(0.80)
        self.assertLessEqual(lo80, lo50)
        self.assertLessEqual(hi50, hi80)

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            analyze([], recent_n=10)


class TestRecommender(unittest.TestCase):
    def setUp(self):
        self.draws = make_draws(400, seed=2)
        self.st = analyze(self.draws, recent_n=50)
        self.filters = Filters.from_stats(self.st)

    def _rec(self, seed=123):
        return Recommender(self.draws, self.st, filters=self.filters, seed=seed)

    def test_all_strategies_produce_valid_tickets(self):
        for name in STRATEGIES:
            with self.subTest(strategy=name):
                tickets = self._rec().generate(5, name)
                self.assertEqual(len(tickets), 5)
                for t in tickets:
                    self.assertEqual(len(set(t.numbers)), 6)
                    self.assertTrue(all(1 <= n <= 45 for n in t.numbers))
                    self.assertEqual(list(t.numbers), sorted(t.numbers))

    def test_filters_respected(self):
        for name in STRATEGIES:
            with self.subTest(strategy=name):
                for t in self._rec().generate(10, name):
                    self.assertTrue(
                        self.filters.accepts(
                            t.numbers,
                            last_draw=self.draws[-1].number_set,
                            past_combos={d.number_set for d in self.draws},
                        )
                    )

    def test_include_and_exclude(self):
        include = {7, 13}
        exclude = {1, 2, 3, 44, 45}
        for name in STRATEGIES:
            with self.subTest(strategy=name):
                tickets = self._rec().generate(
                    5, name, include=include, exclude=exclude
                )
                for t in tickets:
                    self.assertTrue(include <= set(t.numbers))
                    self.assertFalse(exclude & set(t.numbers))

    def test_seed_is_reproducible(self):
        a = self._rec(seed=999).generate(5, "balanced")
        b = self._rec(seed=999).generate(5, "balanced")
        self.assertEqual([t.numbers for t in a], [t.numbers for t in b])

    def test_different_strategies_differ(self):
        a = self._rec(seed=5).generate(5, "hot")
        b = self._rec(seed=5).generate(5, "cold")
        self.assertNotEqual([t.numbers for t in a], [t.numbers for t in b])

    def test_no_duplicate_tickets(self):
        tickets = self._rec().generate(20, "balanced")
        self.assertEqual(len({t.numbers for t in tickets}), len(tickets))

    def test_too_many_includes(self):
        with self.assertRaises(ValueError):
            self._rec().generate(1, "balanced", include={1, 2, 3, 4, 5, 6, 7})

    def test_unknown_strategy(self):
        with self.assertRaises(ValueError):
            self._rec().generate(1, "없는전략")


class TestSectionQuota(unittest.TestCase):
    def setUp(self):
        self.draws = make_draws(400, seed=8)
        self.st = analyze(self.draws, recent_n=50)

    def _rec(self, seed=321):
        return Recommender(self.draws, self.st, seed=seed)

    @staticmethod
    def _counts(numbers, bands):
        out = [0] * len(bands)
        for n in numbers:
            out[band_index(n, bands)] += 1
        return out

    def test_quota_respected_all_strategies(self):
        quota = [0, 2, 3, 1, 0]
        bands = bands_of('decade')
        for name in STRATEGIES:
            with self.subTest(strategy=name):
                tickets = self._rec().generate(10, name, section_quota=quota)
                for t in tickets:
                    self.assertEqual(self._counts(t.numbers, bands), quota)
                    self.assertEqual(len(set(t.numbers)), 6)

    def test_color_band_mode(self):
        quota = [1, 1, 2, 1, 1]
        bands = bands_of('color')
        for t in self._rec().generate(8, 'balanced',
                                      section_quota=quota, band_mode='color'):
            self.assertEqual(self._counts(t.numbers, bands), quota)

    def test_quota_with_include_and_exclude(self):
        quota = [0, 2, 3, 1, 0]
        bands = bands_of('decade')
        tickets = self._rec().generate(
            6, 'balanced', section_quota=quota,
            include={13}, exclude={21, 22, 23},
        )
        for t in tickets:
            self.assertEqual(self._counts(t.numbers, bands), quota)
            self.assertIn(13, t.numbers)
            self.assertFalse({21, 22, 23} & set(t.numbers))

    def test_quota_sum_must_be_six(self):
        with self.assertRaises(ValueError):
            self._rec().generate(1, 'balanced', section_quota=[0, 2, 3, 1, 1])
        with self.assertRaises(ValueError):
            self._rec().generate(1, 'balanced', section_quota=[0, 1, 1, 1, 0])

    def test_quota_length_and_negative(self):
        with self.assertRaises(ValueError):
            self._rec().generate(1, 'balanced', section_quota=[3, 3])
        with self.assertRaises(ValueError):
            self._rec().generate(1, 'balanced', section_quota=[-1, 3, 3, 1, 0])

    def test_quota_conflicts_with_include(self):
        # 10~19 구간에 고정수 2개인데 그 구간 배정은 1개
        with self.assertRaises(ValueError):
            self._rec().generate(
                1, 'balanced', section_quota=[0, 1, 3, 2, 0], include={13, 17})

    def test_quota_impossible_after_exclude(self):
        # 40~45 는 6개뿐인데 3개를 빼면 4개만 남아 5개를 뽑을 수 없다
        with self.assertRaises(ValueError):
            self._rec().generate(
                1, 'balanced', section_quota=[1, 0, 0, 0, 5], exclude={40, 41, 42})

    def test_unknown_band_mode(self):
        with self.assertRaises(ValueError):
            self._rec().generate(1, 'balanced', section_quota=[0, 2, 3, 1, 0],
                                 band_mode='없는모드')

    def test_spread_filter_relaxed_under_quota(self):
        rec = self._rec()
        rec.generate(3, 'balanced', section_quota=[0, 3, 3, 0, 0])
        self.assertEqual(rec.effective_filters.min_section_spread, 1)
        # 지정하지 않으면 원래 값이 유지된다
        rec.generate(3, 'balanced')
        self.assertEqual(rec.effective_filters.min_section_spread, 3)


class TestBacktest(unittest.TestCase):
    def test_runs_and_reports(self):
        draws = make_draws(140, seed=3)
        res = run_backtest(
            draws, "balanced", test_draws=10, tickets_per_draw=5,
            recent_n=30, seed=1, min_history=100,
        )
        self.assertEqual(res.total_tickets, 50)
        self.assertEqual(sum(res.ranks.values()), 50)
        self.assertTrue(0 <= res.mean_matches <= 6)
        self.assertTrue(0.0 <= res.win_rate <= 1.0)

    def test_requires_enough_history(self):
        with self.assertRaises(ValueError):
            run_backtest(make_draws(50, seed=4), "balanced", min_history=100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
