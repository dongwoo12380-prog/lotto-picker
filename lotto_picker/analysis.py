"""역대 당첨번호 통계 분석."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .data import Draw

MIN_NUM, MAX_NUM = 1, 45
ALL_NUMBERS = tuple(range(MIN_NUM, MAX_NUM + 1))

# 번호 구간 (동행복권 공식 색상 구간과 동일)
SECTIONS: tuple[tuple[str, int, int], ...] = (
    ("1~10", 1, 10),
    ("11~20", 11, 20),
    ("21~30", 21, 30),
    ("31~40", 31, 40),
    ("41~45", 41, 45),
)

# "10번대 = 10~19" 처럼 십의 자리로 끊어 보는 방식
DECADE_SECTIONS: tuple[tuple[str, int, int], ...] = (
    ("1~9", 1, 9),
    ("10~19", 10, 19),
    ("20~29", 20, 29),
    ("30~39", 30, 39),
    ("40~45", 40, 45),
)

BAND_MODES: dict[str, tuple[tuple[str, int, int], ...]] = {
    "color": SECTIONS,
    "decade": DECADE_SECTIONS,
}

BAND_MODE_LABELS = {
    "color": "색상 구간 (1~10 / 11~20 / 21~30 / 31~40 / 41~45)",
    "decade": "십의 자리 (1~9 / 10~19 / 20~29 / 30~39 / 40~45)",
}


def bands_of(mode: str) -> tuple[tuple[str, int, int], ...]:
    try:
        return BAND_MODES[mode]
    except KeyError:
        raise ValueError(
            f"알 수 없는 구간 방식 '{mode}'. 사용 가능: {', '.join(BAND_MODES)}"
        ) from None


def band_index(n: int, bands: tuple[tuple[str, int, int], ...]) -> int:
    for i, (_, lo, hi) in enumerate(bands):
        if lo <= n <= hi:
            return i
    raise ValueError(f"범위를 벗어난 번호: {n}")


def section_index(n: int) -> int:
    return band_index(n, SECTIONS)


# --------------------------------------------------------------------------
# 조합 단위 지표
# --------------------------------------------------------------------------

def odd_count(nums) -> int:
    return sum(1 for n in nums if n % 2 == 1)


def consecutive_pairs(nums) -> int:
    """연속한 두 번호 쌍의 개수 (예: 12,13,14 -> 2쌍)."""
    s = sorted(nums)
    return sum(1 for a, b in zip(s, s[1:]) if b - a == 1)


def section_spread(nums) -> int:
    """번호가 걸쳐 있는 구간의 개수 (1~5)."""
    return len({section_index(n) for n in nums})


def ac_value(nums) -> int:
    """AC(Arithmetic Complexity) 값.

    모든 두 번호 차이의 서로 다른 값 개수에서 5를 뺀 값 (0~10).
    값이 클수록 번호가 고르게 흩어져 있다는 뜻이며,
    실제 1등 조합은 7~10에 대부분 몰려 있다.
    """
    s = sorted(nums)
    diffs = {b - a for i, a in enumerate(s) for b in s[i + 1:]}
    return len(diffs) - (len(s) - 1)


def last_digit_sum(nums) -> int:
    return sum(n % 10 for n in nums)


# --------------------------------------------------------------------------
# 통계 집계
# --------------------------------------------------------------------------

@dataclass
class Stats:
    """분석 결과 묶음."""

    total_draws: int
    first_draw_no: int
    last_draw_no: int
    recent_n: int

    freq_all: Counter = field(default_factory=Counter)
    freq_recent: Counter = field(default_factory=Counter)
    gaps: dict[int, int] = field(default_factory=dict)     # 마지막 출현 이후 경과 회차
    bonus_freq: Counter = field(default_factory=Counter)

    odd_dist: Counter = field(default_factory=Counter)
    section_dist: Counter = field(default_factory=Counter)   # 구간별 총 번호 수
    spread_dist: Counter = field(default_factory=Counter)    # 걸친 구간 수 분포
    consecutive_dist: Counter = field(default_factory=Counter)
    carryover_dist: Counter = field(default_factory=Counter)  # 직전 회차와 겹친 개수
    ac_dist: Counter = field(default_factory=Counter)
    last_digit_dist: Counter = field(default_factory=Counter)

    sums: list[int] = field(default_factory=list)
    pair_counts: Counter = field(default_factory=Counter)

    # --- 파생 지표 -------------------------------------------------------
    @property
    def sum_mean(self) -> float:
        return statistics.fmean(self.sums)

    @property
    def sum_stdev(self) -> float:
        return statistics.pstdev(self.sums)

    def sum_range(self, coverage: float = 0.80) -> tuple[int, int]:
        """역대 합계 분포의 중앙 `coverage` 비율을 담는 구간."""
        s = sorted(self.sums)
        tail = (1.0 - coverage) / 2.0
        lo = s[int(len(s) * tail)]
        hi = s[min(len(s) - 1, int(len(s) * (1.0 - tail)))]
        return lo, hi

    def hot(self, k: int = 10) -> list[tuple[int, int]]:
        """최근 구간에서 많이 나온 번호."""
        return sorted(
            self.freq_recent.items(), key=lambda kv: (-kv[1], kv[0])
        )[:k]

    def cold(self, k: int = 10) -> list[tuple[int, int]]:
        """최근 구간에서 적게 나온 번호."""
        return sorted(
            self.freq_recent.items(), key=lambda kv: (kv[1], kv[0])
        )[:k]

    def longest_absent(self, k: int = 10) -> list[tuple[int, int]]:
        """가장 오래 안 나온 번호 (미출현 회차 수)."""
        return sorted(self.gaps.items(), key=lambda kv: (-kv[1], kv[0]))[:k]

    def top_pairs(self, k: int = 10) -> list[tuple[tuple[int, int], int]]:
        """동반 출현이 잦은 궁합수 조합."""
        return sorted(
            self.pair_counts.items(), key=lambda kv: (-kv[1], kv[0])
        )[:k]

    def partners(self, number: int, k: int = 6) -> list[tuple[int, int]]:
        """특정 번호와 함께 나온 빈도가 높은 번호들."""
        out = [
            (other, cnt)
            for (a, b), cnt in self.pair_counts.items()
            if number in (a, b)
            for other in ((b,) if a == number else (a,))
        ]
        out.sort(key=lambda kv: (-kv[1], kv[0]))
        return out[:k]


def analyze(draws: list[Draw], recent_n: int = 50) -> Stats:
    """전체 이력 + 최근 recent_n 회차 기준 통계를 계산한다."""
    if not draws:
        raise ValueError("분석할 데이터가 없습니다.")

    draws = sorted(draws, key=lambda d: d.draw_no)
    recent_n = max(1, min(recent_n, len(draws)))
    recent = draws[-recent_n:]

    st = Stats(
        total_draws=len(draws),
        first_draw_no=draws[0].draw_no,
        last_draw_no=draws[-1].draw_no,
        recent_n=recent_n,
    )

    st.freq_all.update({n: 0 for n in ALL_NUMBERS})
    st.freq_recent.update({n: 0 for n in ALL_NUMBERS})

    last_seen: dict[int, int] = {}
    prev: frozenset[int] | None = None

    for idx, d in enumerate(draws):
        nums = d.numbers
        st.freq_all.update(nums)
        st.bonus_freq[d.bonus] += 1
        st.sums.append(sum(nums))
        st.odd_dist[odd_count(nums)] += 1
        st.spread_dist[section_spread(nums)] += 1
        st.consecutive_dist[consecutive_pairs(nums)] += 1
        st.ac_dist[ac_value(nums)] += 1
        for n in nums:
            st.section_dist[section_index(n)] += 1
            st.last_digit_dist[n % 10] += 1
            last_seen[n] = idx
        if prev is not None:
            st.carryover_dist[len(prev & d.number_set)] += 1
        prev = d.number_set

    for d in recent:
        st.freq_recent.update(d.numbers)
        for i, a in enumerate(d.numbers):
            for b in d.numbers[i + 1:]:
                st.pair_counts[(a, b)] += 1

    last_idx = len(draws) - 1
    st.gaps = {
        n: (last_idx - last_seen[n]) if n in last_seen else len(draws)
        for n in ALL_NUMBERS
    }
    return st


def pair_counts_over(draws: list[Draw]) -> Counter:
    """임의 구간에 대한 궁합수 집계 (추천기에서 재사용)."""
    c: Counter = Counter()
    for d in draws:
        for i, a in enumerate(d.numbers):
            for b in d.numbers[i + 1:]:
                c[(a, b)] += 1
    return c


def partner_map(draws: list[Draw]) -> dict[int, Counter]:
    """번호 -> 함께 나온 번호 카운터."""
    m: dict[int, Counter] = defaultdict(Counter)
    for d in draws:
        for a in d.numbers:
            for b in d.numbers:
                if a != b:
                    m[a][b] += 1
    return m


# --------------------------------------------------------------------------
# 당첨 등수 판정
# --------------------------------------------------------------------------

def rank_of(picked, draw: Draw) -> int:
    """조합의 당첨 등수. 미당첨은 0."""
    matched = len(set(picked) & draw.number_set)
    has_bonus = draw.bonus in set(picked)
    if matched == 6:
        return 1
    if matched == 5 and has_bonus:
        return 2
    if matched == 5:
        return 3
    if matched == 4:
        return 4
    if matched == 3:
        return 5
    return 0
