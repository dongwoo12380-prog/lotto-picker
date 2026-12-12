"""분석/추천 결과를 JSON 직렬화 가능한 형태로 변환.

CLI(main.py)와 웹 서버(webapp.py)가 같은 엔진을 공유하도록,
표현 계층에서 쓰는 자료 변환만 여기에 모아 둔다.
"""

from __future__ import annotations

from .analysis import ALL_NUMBERS, SECTIONS, Stats, rank_of
from .data import Draw
from .recommend import Filters, Ticket


def draw_payload(d: Draw) -> dict:
    return {
        "draw_no": d.draw_no,
        "date": d.draw_date.isoformat(),
        "numbers": list(d.numbers),
        "bonus": d.bonus,
    }


def _counter_list(counter, keys=None) -> list[dict]:
    keys = sorted(counter) if keys is None else keys
    return [{"key": k, "count": counter.get(k, 0)} for k in keys]


def stats_payload(st: Stats, *, top_k: int = 10) -> dict:
    expected = st.total_draws * 6 / 45
    lo50, hi50 = st.sum_range(0.50)
    lo80, hi80 = st.sum_range(0.80)

    return {
        "total_draws": st.total_draws,
        "first_draw_no": st.first_draw_no,
        "last_draw_no": st.last_draw_no,
        "recent_n": st.recent_n,
        "expected_freq": round(expected, 1),
        "numbers": [
            {
                "n": n,
                "all": st.freq_all[n],
                "recent": st.freq_recent[n],
                "gap": st.gaps[n],
                "diff": round(st.freq_all[n] - expected, 1),
            }
            for n in ALL_NUMBERS
        ],
        "hot": [{"n": n, "count": c} for n, c in st.hot(top_k)],
        "cold": [{"n": n, "count": c} for n, c in st.cold(top_k)],
        "absent": [{"n": n, "gap": g} for n, g in st.longest_absent(top_k)],
        "odd_dist": _counter_list(st.odd_dist, list(range(7))),
        "section_dist": [
            {
                "key": label,
                "count": st.section_dist.get(i, 0),
                "size": hi - lo + 1,
            }
            for i, (label, lo, hi) in enumerate(SECTIONS)
        ],
        "spread_dist": _counter_list(st.spread_dist, list(range(1, 6))),
        "consecutive_dist": _counter_list(st.consecutive_dist),
        "carryover_dist": _counter_list(st.carryover_dist),
        "ac_dist": _counter_list(st.ac_dist, list(range(11))),
        "last_digit_dist": _counter_list(st.last_digit_dist, list(range(10))),
        "sum": {
            "mean": round(st.sum_mean, 1),
            "stdev": round(st.sum_stdev, 1),
            "min": min(st.sums),
            "max": max(st.sums),
            "p50": [lo50, hi50],
            "p80": [lo80, hi80],
            "histogram": _sum_histogram(st.sums),
        },
        "top_pairs": [
            {"a": a, "b": b, "count": c} for (a, b), c in st.top_pairs(top_k)
        ],
    }


def _sum_histogram(sums: list[int], bucket: int = 10) -> list[dict]:
    lo = (min(sums) // bucket) * bucket
    hi = (max(sums) // bucket + 1) * bucket
    buckets = {b: 0 for b in range(lo, hi, bucket)}
    for s in sums:
        buckets[(s // bucket) * bucket] += 1
    return [
        {"key": f"{b}~{b + bucket - 1}", "count": c} for b, c in sorted(buckets.items())
    ]


def ticket_payload(t: Ticket) -> dict:
    return {
        "numbers": list(t.numbers),
        "strategy": t.strategy,
        "sum": t.total,
        "odds": t.odds,
        "evens": 6 - t.odds,
        "spread": t.spread,
        "runs": t.runs,
        "ac": t.ac,
    }


def filters_payload(f: Filters) -> dict:
    return {
        "sum_min": f.sum_min,
        "sum_max": f.sum_max,
        "odd_min": f.odd_min,
        "odd_max": f.odd_max,
        "max_consecutive_pairs": f.max_consecutive_pairs,
        "min_section_spread": f.min_section_spread,
        "min_ac": f.min_ac,
        "max_overlap_last": f.max_overlap_last,
    }


RANK_LABEL = {1: "1등", 2: "2등", 3: "3등", 4: "4등", 5: "5등", 0: "미당첨"}


def check_payload(picked: tuple[int, ...], draw: Draw) -> dict:
    matched = sorted(set(picked) & draw.number_set)
    rank = rank_of(picked, draw)
    return {
        "draw": draw_payload(draw),
        "picked": list(picked),
        "matched": matched,
        "matched_count": len(matched),
        "bonus_hit": draw.bonus in set(picked),
        "rank": rank,
        "rank_label": RANK_LABEL[rank],
    }
