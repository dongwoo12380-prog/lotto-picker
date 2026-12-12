"""통계 기반 번호 추천기.

전략별로 각 번호에 가중치를 준 뒤 비복원 가중 추출로 6개를 뽑고,
역대 1등 조합의 통계적 특성(합계·홀짝·구간분포 등)을 벗어나는 조합은
걸러낸다.

주의: 로또 추첨은 매 회 독립적인 균등 확률 사건이다. 아래 전략은
과거 데이터의 패턴을 반영할 뿐, 당첨 확률을 높이지는 않는다.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace

from .analysis import (
    ALL_NUMBERS,
    Stats,
    ac_value,
    bands_of,
    consecutive_pairs,
    odd_count,
    partner_map,
    section_spread,
)
from .data import Draw

STRATEGIES: dict[str, str] = {
    "balanced": "균형형 — 최근 빈도·전체 빈도·미출현 기간을 함께 반영 (기본)",
    "hot": "핫넘버형 — 최근 n회차에 자주 나온 번호에 가중",
    "cold": "콜드넘버형 — 오래 안 나온 번호에 가중",
    "pair": "궁합수형 — 최근 구간에서 동반 출현이 잦은 번호끼리 묶음",
    "random": "완전무작위 — 통계 필터만 적용 (대조군)",
}


@dataclass(frozen=True)
class Ticket:
    """추천 조합 하나."""

    numbers: tuple[int, ...]
    strategy: str

    @property
    def total(self) -> int:
        return sum(self.numbers)

    @property
    def odds(self) -> int:
        return odd_count(self.numbers)

    @property
    def ac(self) -> int:
        return ac_value(self.numbers)

    @property
    def spread(self) -> int:
        return section_spread(self.numbers)

    @property
    def runs(self) -> int:
        return consecutive_pairs(self.numbers)


# --------------------------------------------------------------------------
# 조합 필터
# --------------------------------------------------------------------------

@dataclass
class Filters:
    """역대 데이터에서 도출한 '흔한 조합'의 조건."""

    sum_min: int
    sum_max: int
    odd_min: int = 2
    odd_max: int = 4
    max_consecutive_pairs: int = 1
    min_section_spread: int = 3
    min_ac: int = 7
    max_overlap_last: int = 3          # 직전 회차와 겹치는 최대 개수
    exclude_past_winners: bool = True

    @classmethod
    def from_stats(cls, st: Stats, coverage: float = 0.80) -> "Filters":
        lo, hi = st.sum_range(coverage)
        return cls(sum_min=lo, sum_max=hi)

    def accepts(
        self,
        nums: tuple[int, ...],
        *,
        last_draw: frozenset[int] | None = None,
        past_combos: set[frozenset[int]] | None = None,
    ) -> bool:
        if not (self.sum_min <= sum(nums) <= self.sum_max):
            return False
        if not (self.odd_min <= odd_count(nums) <= self.odd_max):
            return False
        if consecutive_pairs(nums) > self.max_consecutive_pairs:
            return False
        if section_spread(nums) < self.min_section_spread:
            return False
        if ac_value(nums) < self.min_ac:
            return False
        if last_draw is not None and len(last_draw & set(nums)) > self.max_overlap_last:
            return False
        if self.exclude_past_winners and past_combos is not None:
            if frozenset(nums) in past_combos:
                return False
        return True


# --------------------------------------------------------------------------
# 가중치 계산
# --------------------------------------------------------------------------

def _normalize(values: dict[int, float]) -> dict[int, float]:
    """0~1 범위로 정규화."""
    lo = min(values.values())
    hi = max(values.values())
    if hi - lo < 1e-12:
        return {k: 0.5 for k in values}
    return {k: (v - lo) / (hi - lo) for k, v in values.items()}


def build_weights(st: Stats, strategy: str, intensity: float = 1.0) -> dict[int, float]:
    """전략별 번호 가중치. 값이 클수록 뽑힐 확률이 높다.

    intensity: 통계 반영 강도(0이면 균등추출, 1이 기본, 2면 더 공격적).
    """
    recent = _normalize({n: float(st.freq_recent[n]) for n in ALL_NUMBERS})
    overall = _normalize({n: float(st.freq_all[n]) for n in ALL_NUMBERS})
    gap = _normalize({n: float(st.gaps[n]) for n in ALL_NUMBERS})

    if strategy == "hot":
        score = {n: 0.75 * recent[n] + 0.25 * overall[n] for n in ALL_NUMBERS}
    elif strategy == "cold":
        score = {n: 0.60 * gap[n] + 0.40 * (1.0 - recent[n]) for n in ALL_NUMBERS}
    elif strategy == "balanced":
        score = {
            n: 0.45 * recent[n] + 0.25 * overall[n] + 0.30 * gap[n]
            for n in ALL_NUMBERS
        }
    elif strategy in ("pair", "random"):
        score = {n: 0.5 for n in ALL_NUMBERS}
    else:
        raise ValueError(f"알 수 없는 전략: {strategy}")

    # 균등(1.0) 대비 최대 ±(intensity) 배율. 0 이하가 되지 않도록 보정.
    return {n: max(0.05, 1.0 + intensity * (score[n] - 0.5) * 2.0) for n in ALL_NUMBERS}


def weighted_sample(weights: dict[int, float], k: int, rng: random.Random) -> tuple[int, ...]:
    """비복원 가중 추출 (Efraimidis-Spirakis 알고리즘)."""
    keys = []
    for n, w in weights.items():
        u = rng.random() or 1e-12
        keys.append((u ** (1.0 / w), n))
    keys.sort(reverse=True)
    return tuple(sorted(n for _, n in keys[:k]))


# --------------------------------------------------------------------------
# 추천 생성
# --------------------------------------------------------------------------

class Recommender:
    """분석 결과를 받아 조합을 생성한다."""

    def __init__(
        self,
        draws: list[Draw],
        st: Stats,
        *,
        filters: Filters | None = None,
        seed: int | None = None,
    ):
        self.draws = sorted(draws, key=lambda d: d.draw_no)
        self.st = st
        self.filters = filters or Filters.from_stats(st)
        self._seed = seed
        self.rng = random.Random(seed)
        self.last_draw = self.draws[-1].number_set if self.draws else frozenset()
        self.past_combos = {d.number_set for d in self.draws}
        self._partners = partner_map(self.draws[-st.recent_n:])
        self.include: frozenset[int] = frozenset()
        self.exclude: frozenset[int] = frozenset()
        self._band_pool: list[list[int]] = []   # 구간별 뽑을 수 있는 번호
        self._quota_need: list[int] = []        # 구간별 더 뽑아야 하는 개수
        self.effective_filters = self.filters   # 실제 적용된 필터 (표시용)
        self.relaxed_count = 0                  # 필터를 못 지킨 조합 수

    # --- 전략별 1회 시도 -------------------------------------------------
    def _pool(self, strategy: str, intensity: float) -> dict[int, float]:
        weights = build_weights(self.st, strategy, intensity)
        return {
            n: w
            for n, w in weights.items()
            if n not in self.exclude and n not in self.include
        }

    def _draw_candidate(self, strategy: str, intensity: float) -> tuple[int, ...]:
        if self._quota_need:
            return self._draw_quota_candidate(strategy, intensity)
        if strategy == "pair":
            return self._draw_pair_candidate(intensity)
        need = 6 - len(self.include)
        picked = weighted_sample(self._pool(strategy, intensity), need, self.rng)
        return tuple(sorted(set(picked) | self.include))

    def _draw_pair_candidate(self, intensity: float) -> tuple[int, ...]:
        """씨앗 번호를 뽑고, 궁합수(동반 출현 빈도)로 확장한다."""
        picked = set(self.include)
        pool = self._pool("balanced", intensity)
        if len(picked) < 2:
            picked |= set(weighted_sample(pool, 2 - len(picked), self.rng))
        while len(picked) < 6:
            cand: dict[int, float] = {}
            for n in ALL_NUMBERS:
                if n in picked or n in self.exclude:
                    continue
                affinity = sum(self._partners[s].get(n, 0) for s in picked)
                cand[n] = 1.0 + intensity * affinity
            picked.add(self._roulette(cand))
        return tuple(sorted(picked))

    # --- 구간별 개수 지정 ------------------------------------------------
    def _draw_quota_candidate(self, strategy: str, intensity: float) -> tuple[int, ...]:
        """구간마다 정해진 개수만큼, 그 구간 안에서 가중 추출한다."""
        if strategy == "pair":
            return self._draw_quota_pair_candidate(intensity)

        weights = build_weights(self.st, strategy, intensity)
        picked = set(self.include)
        for i, need in enumerate(self._quota_need):
            if need <= 0:
                continue
            pool = {n: weights[n] for n in self._band_pool[i]}
            picked |= set(weighted_sample(pool, need, self.rng))
        return tuple(sorted(picked))

    def _draw_quota_pair_candidate(self, intensity: float) -> tuple[int, ...]:
        """구간 할당을 지키면서 궁합수가 높은 번호를 한 개씩 채운다."""
        picked = set(self.include)
        slots: list[int] = []
        for i, need in enumerate(self._quota_need):
            slots.extend([i] * need)
        self.rng.shuffle(slots)

        for i in slots:
            cand: dict[int, float] = {}
            for n in self._band_pool[i]:
                if n in picked:
                    continue
                affinity = sum(self._partners[s].get(n, 0) for s in picked)
                cand[n] = 1.0 + intensity * affinity
            picked.add(self._roulette(cand))
        return tuple(sorted(picked))

    def _roulette(self, weights: dict[int, float]) -> int:
        """가중치에 비례해 하나를 고른다 (룰렛휠)."""
        total = sum(weights.values())
        r = self.rng.uniform(0, total)
        acc = 0.0
        for n, w in weights.items():
            acc += w
            if acc >= r:
                return n
        return next(reversed(weights))

    def _setup_quota(
        self, section_quota, band_mode: str
    ) -> None:
        """구간별 개수 지정을 검증하고 구간별 후보 풀을 준비한다."""
        bands = bands_of(band_mode)
        quota = [int(x) for x in section_quota]
        if len(quota) != len(bands):
            raise ValueError(f"구간 개수는 {len(bands)}개를 지정해야 합니다.")
        if any(q < 0 for q in quota):
            raise ValueError("구간별 개수는 0 이상이어야 합니다.")
        if sum(quota) != 6:
            raise ValueError(f"구간별 개수의 합이 6이어야 합니다 (현재 {sum(quota)}개).")

        self._band_pool = []
        self._quota_need = []
        for i, (label, lo, hi) in enumerate(bands):
            inc_here = sum(1 for n in self.include if lo <= n <= hi)
            if inc_here > quota[i]:
                raise ValueError(
                    f"{label} 구간의 고정수가 {inc_here}개인데 지정한 개수는 {quota[i]}개입니다."
                )
            pool = [
                n for n in range(lo, hi + 1)
                if n not in self.exclude and n not in self.include
            ]
            need = quota[i] - inc_here
            if len(pool) < need:
                raise ValueError(
                    f"{label} 구간에서 {quota[i]}개를 뽑을 수 없습니다. "
                    f"제외하고 남은 번호가 {len(pool) + inc_here}개뿐입니다."
                )
            self._band_pool.append(pool)
            self._quota_need.append(need)

    # --- 공개 메서드 -----------------------------------------------------
    def generate(
        self,
        count: int = 5,
        strategy: str = "balanced",
        *,
        intensity: float = 1.0,
        apply_filters: bool = True,
        max_attempts_per_ticket: int = 3000,
        avoid_duplicates: bool = True,
        include: frozenset[int] | set[int] | None = None,
        exclude: frozenset[int] | set[int] | None = None,
        section_quota: list[int] | tuple[int, ...] | None = None,
        band_mode: str = "decade",
    ) -> list[Ticket]:
        if strategy not in STRATEGIES:
            raise ValueError(
                f"알 수 없는 전략 '{strategy}'. 사용 가능: {', '.join(STRATEGIES)}"
            )
        self.include = frozenset(include or ())
        self.exclude = frozenset(exclude or ()) - self.include
        if len(self.include) > 6:
            raise ValueError("고정 번호는 최대 6개까지 지정할 수 있습니다.")
        if len(ALL_NUMBERS) - len(self.exclude) < 6:
            raise ValueError("제외 번호가 너무 많아 6개를 뽑을 수 없습니다.")

        if section_quota is None:
            self._band_pool = []
            self._quota_need = []
            self.effective_filters = self.filters
        else:
            self._setup_quota(section_quota, band_mode)
            # 구간 배분을 직접 지정했으므로 구간 분산 필터는 의미가 없다.
            self.effective_filters = replace(self.filters, min_section_spread=1)

        if self._seed is not None:
            # 같은 시드라도 전략이 다르면 다른 난수열을 쓰도록 분기시킨다.
            # (str 시드는 sha512 기반이라 실행 간 재현성이 보장된다)
            self.rng = random.Random(f"{self._seed}:{strategy}")

        tickets: list[Ticket] = []
        seen: set[tuple[int, ...]] = set()
        self.relaxed_count = 0

        for _ in range(count):
            chosen: tuple[int, ...] | None = None
            for _attempt in range(max_attempts_per_ticket):
                cand = self._draw_candidate(strategy, intensity)
                if avoid_duplicates and cand in seen:
                    continue
                if apply_filters and not self.effective_filters.accepts(
                    cand,
                    last_draw=self.last_draw,
                    past_combos=self.past_combos,
                ):
                    continue
                chosen = cand
                break
            if chosen is None:
                # 필터가 너무 빡빡하면 필터를 풀고 한 장 확보한다.
                chosen = self._draw_candidate(strategy, intensity)
                self.relaxed_count += 1
            seen.add(chosen)
            tickets.append(Ticket(numbers=chosen, strategy=strategy))
        return tickets
