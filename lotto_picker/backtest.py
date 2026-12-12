"""전략 백테스트.

과거 각 회차 시점에서 '그 회차 직전까지의 데이터만' 사용해 번호를 생성한 뒤,
실제 당첨번호와 몇 개나 맞았는지 집계한다. 전략이 무작위 대비 실제로
나은지 확인하기 위한 검증 도구다.
"""

from __future__ import annotations

import statistics
from collections import Counter
from dataclasses import dataclass, field

from .analysis import Stats, analyze, rank_of
from .data import Draw
from .recommend import Filters, Recommender

# 무작위 6개를 뽑았을 때 기대 적중 개수 = 6 * 6/45
RANDOM_EXPECTED_MATCHES = 36 / 45


@dataclass
class BacktestResult:
    strategy: str
    draws_tested: int
    tickets_per_draw: int
    matches: list[int] = field(default_factory=list)
    ranks: Counter = field(default_factory=Counter)

    @property
    def total_tickets(self) -> int:
        return len(self.matches)

    @property
    def mean_matches(self) -> float:
        return statistics.fmean(self.matches) if self.matches else 0.0

    @property
    def stdev_matches(self) -> float:
        return statistics.pstdev(self.matches) if len(self.matches) > 1 else 0.0

    @property
    def match_dist(self) -> Counter:
        return Counter(self.matches)

    @property
    def win_rate(self) -> float:
        """5등(3개 적중) 이상 비율."""
        wins = sum(c for r, c in self.ranks.items() if r > 0)
        return wins / self.total_tickets if self.total_tickets else 0.0

    @property
    def z_score(self) -> float:
        """무작위 기대치 대비 표준화 점수. |z| < 2 면 무작위와 구분 불가."""
        if self.total_tickets < 2 or self.stdev_matches == 0:
            return 0.0
        se = self.stdev_matches / (self.total_tickets ** 0.5)
        return (self.mean_matches - RANDOM_EXPECTED_MATCHES) / se


def run_backtest(
    draws: list[Draw],
    strategy: str,
    *,
    test_draws: int = 50,
    tickets_per_draw: int = 10,
    recent_n: int = 50,
    intensity: float = 1.0,
    apply_filters: bool = True,
    seed: int | None = None,
    min_history: int = 100,
) -> BacktestResult:
    draws = sorted(draws, key=lambda d: d.draw_no)
    if len(draws) < min_history + 1:
        raise ValueError(f"백테스트에는 최소 {min_history + 1}회차 데이터가 필요합니다.")

    test_draws = min(test_draws, len(draws) - min_history)
    result = BacktestResult(
        strategy=strategy,
        draws_tested=test_draws,
        tickets_per_draw=tickets_per_draw,
    )

    start = len(draws) - test_draws
    for i in range(start, len(draws)):
        history = draws[:i]
        target = draws[i]
        st: Stats = analyze(history, recent_n=recent_n)
        rec = Recommender(
            history,
            st,
            filters=Filters.from_stats(st) if apply_filters else None,
            seed=None if seed is None else seed + i,
        )
        tickets = rec.generate(
            tickets_per_draw,
            strategy,
            intensity=intensity,
            apply_filters=apply_filters,
            avoid_duplicates=False,
        )
        for t in tickets:
            result.matches.append(len(set(t.numbers) & target.number_set))
            result.ranks[rank_of(t.numbers, target)] += 1

    return result
