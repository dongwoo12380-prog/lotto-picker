"""터미널 출력 서식."""

from __future__ import annotations

import os
import sys
import unicodedata

from .analysis import SECTIONS, Stats, section_index
from .recommend import Filters, Ticket

WIDTH = 74

# 동행복권 공을 흉내 낸 구간별 색상 (256색 배경)
_BALL_COLORS = ((220, 232), (27, 231), (196, 231), (240, 231), (34, 231))

_COLOR_ON = True


def init_console() -> None:
    """Windows 콘솔에서 ANSI 이스케이프와 UTF-8 출력을 켠다."""
    global _COLOR_ON
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            # ENABLE_PROCESSED_OUTPUT | ENABLE_VIRTUAL_TERMINAL_PROCESSING
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
        except Exception:
            _COLOR_ON = False
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        _COLOR_ON = False


def set_color(enabled: bool) -> None:
    global _COLOR_ON
    _COLOR_ON = enabled


def _c(text: str, code: str) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if _COLOR_ON else text


def dim(text: str) -> str:
    return _c(text, "2")


def bold(text: str) -> str:
    return _c(text, "1")


def ball(n: int) -> str:
    """번호를 색 공 모양으로."""
    bg, fg = _BALL_COLORS[section_index(n)]
    body = f"{n:2d}"
    if not _COLOR_ON:
        return f"[{body}]"
    return f"\x1b[48;5;{bg}m\x1b[38;5;{fg}m\x1b[1m {body} \x1b[0m"


def balls(nums, bonus: int | None = None) -> str:
    out = " ".join(ball(n) for n in nums)
    if bonus is not None:
        out += "  " + dim("+") + " " + ball(bonus)
    return out


def cell_width(text: str) -> int:
    """한글 등 전각 문자를 2칸으로 세는 표시 폭."""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def pad(text: str, width: int, align: str = "<") -> str:
    """전각 문자를 고려한 문자열 패딩."""
    space = max(0, width - cell_width(text))
    if align == ">":
        return " " * space + text
    if align == "^":
        left = space // 2
        return " " * left + text + " " * (space - left)
    return text + " " * space


def rule(char: str = "─") -> str:
    return dim(char * WIDTH)


def header(title: str) -> str:
    pad = max(0, WIDTH - len(title) - 4)
    return "\n" + bold(f"── {title} ") + dim("─" * pad)


def bar(value: float, vmax: float, width: int = 24) -> str:
    if vmax <= 0:
        return ""
    filled = int(round(width * value / vmax))
    return "█" * filled + dim("·" * (width - filled))


def _pct(part: int, whole: int) -> str:
    return f"{(100.0 * part / whole):5.1f}%" if whole else "   0.0%"


# --------------------------------------------------------------------------
# 분석 리포트
# --------------------------------------------------------------------------

def render_analysis(st: Stats, *, top_k: int = 10) -> str:
    L: list[str] = []
    add = L.append

    add(header("데이터 개요"))
    add(
        f"  분석 대상   {st.first_draw_no}회차 ~ {st.last_draw_no}회차 "
        f"(총 {st.total_draws}회)"
    )
    add(f"  최근 구간   최근 {st.recent_n}회차")

    # 전체 출현 빈도 -------------------------------------------------------
    add(header("전체 회차 번호별 출현 횟수"))
    expected = st.total_draws * 6 / 45
    vmax = max(st.freq_all.values())
    for row_start in range(1, 46, 5):
        cells = []
        for n in range(row_start, min(row_start + 5, 46)):
            cnt = st.freq_all[n]
            diff = cnt - expected
            mark = "▲" if diff > 0 else ("▼" if diff < 0 else " ")
            cells.append(f"{ball(n)} {cnt:4d}{mark}")
        add("  " + "  ".join(cells))
    add(dim(f"  기대 출현 횟수 {expected:.1f}회 대비 ▲많음 / ▼적음 "
            f"(최다 {vmax}회)"))

    # 최근 구간 핫/콜드 ----------------------------------------------------
    add(header(f"최근 {st.recent_n}회차 핫넘버 / 콜드넘버"))
    hot = st.hot(top_k)
    cold = st.cold(top_k)
    hmax = max((c for _, c in hot), default=1)
    add(bold("  [핫] 자주 나온 번호"))
    for n, c in hot:
        add(f"    {ball(n)} {c:3d}회  {bar(c, hmax, 20)}")
    add(bold("  [콜드] 적게 나온 번호"))
    for n, c in cold:
        add(f"    {ball(n)} {c:3d}회  {bar(c, hmax, 20)}")

    # 미출현 기간 ---------------------------------------------------------
    add(header("장기 미출현 번호"))
    absent = st.longest_absent(top_k)
    amax = max((g for _, g in absent), default=1)
    for n, g in absent:
        label = "직전 회차 당첨" if g == 0 else f"{g}회차째 미출현"
        add(f"    {ball(n)} {label:>14s}  {bar(g, amax, 20)}")

    # 홀짝 -----------------------------------------------------------------
    add(header("홀짝 구성 분포"))
    omax = max(st.odd_dist.values())
    for k in range(7):
        v = st.odd_dist.get(k, 0)
        add(f"    홀 {k}: 짝 {6 - k}   {v:5d}회 {_pct(v, st.total_draws)}  "
            f"{bar(v, omax, 20)}")

    # 구간 분포 ------------------------------------------------------------
    add(header("번호 구간별 분포"))
    smax = max(st.section_dist.values())
    total_numbers = st.total_draws * 6
    for i, (label, lo, hi) in enumerate(SECTIONS):
        v = st.section_dist.get(i, 0)
        size = hi - lo + 1
        add(f"    {label:>6s} ({size:2d}개)  {v:6d}개 {_pct(v, total_numbers)}  "
            f"{bar(v, smax, 20)}")
    add(bold("  한 조합이 걸친 구간 수"))
    pmax = max(st.spread_dist.values())
    for k in sorted(st.spread_dist):
        v = st.spread_dist[k]
        add(f"    {k}개 구간   {v:5d}회 {_pct(v, st.total_draws)}  {bar(v, pmax, 20)}")

    # 합계 -----------------------------------------------------------------
    add(header("당첨번호 합계"))
    lo80, hi80 = st.sum_range(0.80)
    lo50, hi50 = st.sum_range(0.50)
    add(f"    평균 {st.sum_mean:.1f}   표준편차 {st.sum_stdev:.1f}   "
        f"최소 {min(st.sums)}   최대 {max(st.sums)}")
    add(f"    중앙 50% 구간  {lo50} ~ {hi50}")
    add(f"    중앙 80% 구간  {lo80} ~ {hi80}   " + dim("(추천 필터 기본값)"))

    # 연속번호 / 이월수 / AC ------------------------------------------------
    add(header("연속번호 · 이월수 · AC값"))
    add(bold("  연속번호 쌍"))
    cmax = max(st.consecutive_dist.values())
    for k in sorted(st.consecutive_dist):
        v = st.consecutive_dist[k]
        add(f"    {k}쌍  {v:5d}회 {_pct(v, st.total_draws)}  {bar(v, cmax, 20)}")
    add(bold("  직전 회차와 겹친 번호 개수(이월수)"))
    ktotal = sum(st.carryover_dist.values())
    kmax = max(st.carryover_dist.values())
    for k in sorted(st.carryover_dist):
        v = st.carryover_dist[k]
        add(f"    {k}개  {v:5d}회 {_pct(v, ktotal)}  {bar(v, kmax, 20)}")
    add(bold("  AC값 (번호 흩어짐 정도, 0~10)"))
    acmax = max(st.ac_dist.values())
    for k in sorted(st.ac_dist):
        v = st.ac_dist[k]
        add(f"    {k:2d}  {v:5d}회 {_pct(v, st.total_draws)}  {bar(v, acmax, 20)}")

    # 궁합수 ---------------------------------------------------------------
    add(header(f"최근 {st.recent_n}회차 궁합수 (동반 출현 상위)"))
    for (a, b), c in st.top_pairs(top_k):
        add(f"    {ball(a)} {ball(b)}   {c}회 동반 출현")

    return "\n".join(L)


# --------------------------------------------------------------------------
# 추천 결과
# --------------------------------------------------------------------------

def render_tickets(
    tickets: list[Ticket],
    st: Stats,
    filters: Filters,
    strategy_desc: str,
) -> str:
    L: list[str] = []
    add = L.append

    add(header("추천 번호"))
    add(dim(f"  전략: {strategy_desc}"))
    add(dim(f"  기준: {st.last_draw_no}회차까지의 데이터 / 최근 {st.recent_n}회차 가중"))
    add("")
    for i, t in enumerate(tickets, 1):
        add(f"  {bold(chr(64 + i) if i <= 26 else str(i))}.  {balls(t.numbers)}")
        add(
            dim(
                f"      합계 {t.total:3d} · 홀{t.odds}:짝{6 - t.odds} · "
                f"{t.spread}개 구간 · 연속 {t.runs}쌍 · AC {t.ac}"
            )
        )
    add("")
    add(dim(f"  적용 필터: 합계 {filters.sum_min}~{filters.sum_max} · "
            f"홀수 {filters.odd_min}~{filters.odd_max}개 · "
            f"연속 {filters.max_consecutive_pairs}쌍 이하 · "
            f"{filters.min_section_spread}개 구간 이상 · "
            f"AC {filters.min_ac} 이상"))
    add(dim(f"             직전 회차와 {filters.max_overlap_last}개 초과 중복 제외 · "
            f"역대 1등 조합과 동일한 번호 제외"))
    return "\n".join(L)


def disclaimer() -> str:
    return (
        "\n"
        + rule()
        + "\n"
        + dim(
            "  로또 추첨은 매 회 독립적인 균등 확률 사건입니다. 과거 통계는 어떤 번호의\n"
            "  당첨 확률도 바꾸지 못하며, 1등 확률은 조합에 관계없이 1/8,145,060 입니다.\n"
            "  이 프로그램은 데이터 분석 학습·재미용이며 구매는 감당 가능한 범위에서."
        )
    )
