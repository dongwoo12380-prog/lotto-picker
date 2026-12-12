"""파이썬 엔진의 통계 수치를 JSON 으로 덤프한다 (JS 포팅 검증용).

tools/parity_check.js 가 같은 데이터로 계산한 값과 비교해, 브라우저용
engine.js 포팅이 파이썬판과 완전히 동일한지 확인한다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lotto_picker.analysis import (  # noqa: E402
    ALL_NUMBERS,
    ac_value,
    analyze,
    consecutive_pairs,
    odd_count,
    section_spread,
)
from lotto_picker.data import load_history  # noqa: E402


def counter_to_obj(counter) -> dict[str, int]:
    return {str(k): v for k, v in sorted(counter.items())}


def main() -> int:
    draws = load_history(update=False, verbose=False)
    out = {}

    for recent_n in (20, 50, 150):
        st = analyze(draws, recent_n=recent_n)
        out[f"recent_{recent_n}"] = {
            "total_draws": st.total_draws,
            "first_draw_no": st.first_draw_no,
            "last_draw_no": st.last_draw_no,
            "recent_n": st.recent_n,
            "freq_all": counter_to_obj({n: st.freq_all[n] for n in ALL_NUMBERS}),
            "freq_recent": counter_to_obj({n: st.freq_recent[n] for n in ALL_NUMBERS}),
            "gaps": counter_to_obj(st.gaps),
            "odd_dist": counter_to_obj(st.odd_dist),
            "section_dist": counter_to_obj(st.section_dist),
            "spread_dist": counter_to_obj(st.spread_dist),
            "consecutive_dist": counter_to_obj(st.consecutive_dist),
            "carryover_dist": counter_to_obj(st.carryover_dist),
            "ac_dist": counter_to_obj(st.ac_dist),
            "last_digit_dist": counter_to_obj(st.last_digit_dist),
            "sum_mean": round(st.sum_mean, 9),
            "sum_stdev": round(st.sum_stdev, 9),
            "sum_p50": list(st.sum_range(0.50)),
            "sum_p80": list(st.sum_range(0.80)),
            "hot": [list(x) for x in st.hot(12)],
            "cold": [list(x) for x in st.cold(12)],
            "absent": [list(x) for x in st.longest_absent(12)],
            "top_pairs": [[a, b, c] for (a, b), c in st.top_pairs(12)],
        }

    # 조합 단위 지표도 같은지 확인한다
    samples = [
        [1, 2, 3, 4, 5, 6],
        [3, 8, 15, 22, 34, 41],
        [6, 7, 11, 15, 39, 43],
        [1, 2, 3, 40, 44, 45],
        [10, 20, 30, 40, 41, 45],
        [5, 6, 7, 8, 20, 35],
    ]
    out["metrics"] = [
        {
            "nums": s,
            "odd": odd_count(s),
            "runs": consecutive_pairs(s),
            "spread": section_spread(s),
            "ac": ac_value(s),
            "sum": sum(s),
        }
        for s in samples
    ]

    print(json.dumps(out, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
