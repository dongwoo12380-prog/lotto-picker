"""로또 6/45 분석 & 추천기 — CLI 진입점.

사용 예
    python main.py update                      # 최신 당첨번호 내려받기
    python main.py analyze --recent 50          # 통계 분석 리포트
    python main.py recommend -c 5 -s balanced   # 번호 추천
    python main.py backtest -s all              # 전략 검증
    python main.py check 3 8 15 22 34 41        # 내 번호 채점
    python main.py show --draw 1235             # 특정 회차 결과
"""

from __future__ import annotations

import argparse
import sys

from lotto_picker import display
from lotto_picker.analysis import BAND_MODE_LABELS, BAND_MODES, analyze, bands_of, rank_of
from lotto_picker.backtest import RANDOM_EXPECTED_MATCHES, run_backtest
from lotto_picker.data import DataError, load_history
from lotto_picker.display import balls, bold, dim, header, rule
from lotto_picker.recommend import STRATEGIES, Filters, Recommender

RANK_LABEL = {1: "1등", 2: "2등", 3: "3등", 4: "4등", 5: "5등", 0: "미당첨"}


# --------------------------------------------------------------------------
# 인자 파싱 도우미
# --------------------------------------------------------------------------

def parse_numbers(tokens: list[str]) -> list[int]:
    """'3 8 15' / '3,8,15' 둘 다 허용."""
    out: list[int] = []
    for tok in tokens:
        for part in tok.replace(",", " ").split():
            try:
                n = int(part)
            except ValueError:
                raise SystemExit(f"숫자가 아닙니다: {part!r}")
            if not 1 <= n <= 45:
                raise SystemExit(f"1~45 범위를 벗어났습니다: {n}")
            out.append(n)
    return out


def _load(args) -> list:
    if getattr(args, "offline", False):
        return load_history(update=False)
    print(dim("데이터 확인 중..."))
    return load_history(update=True, verbose=True)


# --------------------------------------------------------------------------
# 명령 구현
# --------------------------------------------------------------------------

def cmd_update(args) -> int:
    draws = load_history(update=True, verbose=True)
    last = draws[-1]
    print(header("최신 회차"))
    print(f"  {last.draw_no}회차 ({last.draw_date})")
    print(f"  {balls(last.numbers, last.bonus)}")
    return 0


def cmd_show(args) -> int:
    draws = _load(args)
    by_no = {d.draw_no: d for d in draws}
    if args.draw:
        target = by_no.get(args.draw)
        if target is None:
            print(f"{args.draw}회차 데이터가 없습니다.")
            return 1
        targets = [target]
    else:
        targets = draws[-args.count:]
    print(header(f"당첨번호 ({len(targets)}회차)"))
    for d in targets:
        print(f"  {d.draw_no:>5d}회 {dim(str(d.draw_date))}  {balls(d.numbers, d.bonus)}")
    return 0


def cmd_analyze(args) -> int:
    draws = _load(args)
    st = analyze(draws, recent_n=args.recent)
    print(display.render_analysis(st, top_k=args.top))
    print(display.disclaimer())
    return 0


def cmd_recommend(args) -> int:
    draws = _load(args)
    st = analyze(draws, recent_n=args.recent)

    filters = Filters.from_stats(st, coverage=args.coverage)
    if args.no_filter:
        filters.sum_min, filters.sum_max = 21, 255
        filters.odd_min, filters.odd_max = 0, 6
        filters.max_consecutive_pairs = 5
        filters.min_section_spread = 1
        filters.min_ac = 0
        filters.max_overlap_last = 6

    rec = Recommender(draws, st, filters=filters, seed=args.seed)
    include = set(parse_numbers(args.include)) if args.include else set()
    exclude = set(parse_numbers(args.exclude)) if args.exclude else set()

    quota = None
    if args.sections:
        quota = [int(v) for v in " ".join(args.sections).replace(",", " ").split()]

    try:
        tickets = rec.generate(
            count=args.count,
            strategy=args.strategy,
            intensity=args.intensity,
            apply_filters=not args.no_filter,
            include=include,
            exclude=exclude,
            section_quota=quota,
            band_mode=args.band_mode,
        )
    except ValueError as exc:
        raise SystemExit(f"[설정 오류] {exc}")

    print(display.render_tickets(
        tickets, st, rec.effective_filters, STRATEGIES[args.strategy]))
    if quota is not None:
        bands = bands_of(args.band_mode)
        parts = [f"{label} {q}개" for (label, _, _), q in zip(bands, quota) if q]
        print(dim(f"  구간 배분: {' · '.join(parts)}  [{BAND_MODE_LABELS[args.band_mode]}]"))
    if include:
        print(dim(f"  고정 번호: {sorted(include)}"))
    if exclude:
        print(dim(f"  제외 번호: {sorted(exclude)}"))
    if rec.relaxed_count:
        print(dim(f"  ※ {rec.relaxed_count}개 조합은 조건이 너무 좁아 통계 필터를 적용하지 못했습니다."))
    print(display.disclaimer())
    return 0


def cmd_backtest(args) -> int:
    draws = _load(args)
    names = list(STRATEGIES) if args.strategy == "all" else [args.strategy]

    print(header("백테스트"))
    print(
        dim(
            f"  최근 {args.test_draws}회차 × 전략당 {args.tickets}장 · "
            f"각 회차 직전까지의 데이터만 사용"
        )
    )
    print(dim(f"  무작위 기대 적중 = {RANDOM_EXPECTED_MATCHES:.3f}개 / 장"))
    print()
    cols = (("전략", 10, "<"), ("평균적중", 8, ">"), ("무작위대비", 10, ">"),
            ("z", 7, ">"), ("3개+", 7, ">"), ("4개+", 6, ">"), ("5개+", 6, ">"))
    print("  " + " ".join(display.pad(t, w, a) for t, w, a in cols))
    print("  " + dim("-" * (sum(w for _, w, _ in cols) + len(cols) - 1)))

    for name in names:
        res = run_backtest(
            draws,
            name,
            test_draws=args.test_draws,
            tickets_per_draw=args.tickets,
            recent_n=args.recent,
            intensity=args.intensity,
            apply_filters=not args.no_filter,
            seed=args.seed,
        )
        dist = res.match_dist
        m3 = sum(c for k, c in dist.items() if k >= 3)
        m4 = sum(c for k, c in dist.items() if k >= 4)
        m5 = sum(c for k, c in dist.items() if k >= 5)
        delta = res.mean_matches - RANDOM_EXPECTED_MATCHES
        print(
            f"  {name:<10s} {res.mean_matches:8.3f} {delta:+10.3f} "
            f"{res.z_score:7.2f} {m3:7d} {m4:6d} {m5:6d}"
        )

    print()
    print(
        dim(
            "  z 절대값이 2 미만이면 무작위와 통계적으로 구분되지 않습니다.\n"
            "  어떤 전략도 장기적으로 무작위를 이기지 못하는 것이 정상입니다."
        )
    )
    return 0


def cmd_check(args) -> int:
    nums = parse_numbers(args.numbers)
    if len(set(nums)) != 6:
        raise SystemExit("서로 다른 번호 6개를 입력하세요.")
    picked = tuple(sorted(set(nums)))

    draws = _load(args)
    by_no = {d.draw_no: d for d in draws}
    target = by_no.get(args.draw) if args.draw else draws[-1]
    if target is None:
        print(f"{args.draw}회차 데이터가 없습니다.")
        return 1

    matched = sorted(set(picked) & target.number_set)
    rank = rank_of(picked, target)

    print(header(f"{target.draw_no}회차 채점 ({target.draw_date})"))
    print(f"  당첨번호  {balls(target.numbers, target.bonus)}")
    print(f"  내 번호   {balls(picked)}")
    print()
    print(f"  일치 {len(matched)}개" + (f"  {balls(matched)}" if matched else ""))
    if target.bonus in picked:
        print(f"  보너스 번호 적중  {display.ball(target.bonus)}")
    print(f"  결과: {bold(RANK_LABEL[rank])}")
    return 0


def cmd_strategies(args) -> int:
    print(header("추천 전략"))
    for name, desc in STRATEGIES.items():
        print(f"  {bold(name):<20s} {desc}")
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="lotto",
        description="역대 로또 6/45 당첨번호 분석 및 번호 추천기",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--no-color", action="store_true", help="색상 출력 끄기")
    p.add_argument(
        "--offline",
        action="store_true",
        help="네트워크 갱신 없이 저장된 데이터만 사용",
    )
    sub = p.add_subparsers(dest="command")

    sp = sub.add_parser("update", help="최신 당첨번호 내려받기")
    sp.set_defaults(func=cmd_update)

    sp = sub.add_parser("show", help="당첨번호 확인")
    sp.add_argument("--draw", type=int, help="특정 회차 번호")
    sp.add_argument("-n", "--count", type=int, default=10, help="최근 N회차 (기본 10)")
    sp.set_defaults(func=cmd_show)

    sp = sub.add_parser("analyze", help="통계 분석 리포트")
    sp.add_argument("-r", "--recent", type=int, default=50,
                    help="핫/콜드·궁합수 기준 최근 회차 수 (기본 50)")
    sp.add_argument("-t", "--top", type=int, default=10, help="순위 표시 개수 (기본 10)")
    sp.set_defaults(func=cmd_analyze)

    sp = sub.add_parser("recommend", aliases=["rec"], help="번호 추천")
    sp.add_argument("-c", "--count", type=int, default=5, help="추천 조합 수 (기본 5)")
    sp.add_argument("-s", "--strategy", default="balanced", choices=list(STRATEGIES),
                    help="추천 전략 (기본 balanced)")
    sp.add_argument("-r", "--recent", type=int, default=50,
                    help="가중치에 사용할 최근 회차 수 (기본 50)")
    sp.add_argument("-i", "--intensity", type=float, default=1.0,
                    help="통계 반영 강도 0~2 (0=균등, 기본 1.0)")
    sp.add_argument("--coverage", type=float, default=0.80,
                    help="합계 필터가 커버할 역대 분포 비율 (기본 0.80)")
    sp.add_argument("--include", nargs="+", default=None, help="반드시 포함할 번호")
    sp.add_argument("--exclude", nargs="+", default=None, help="제외할 번호")
    sp.add_argument(
        "--sections", nargs="+", default=None, metavar="N",
        help="구간별 개수 5개, 합이 6 (예: --sections 0,2,3,1,0)",
    )
    sp.add_argument(
        "--band-mode", default="decade", choices=list(BAND_MODES),
        help="구간 기준 — decade: 1~9/10~19/20~29/30~39/40~45 (기본), "
             "color: 1~10/11~20/21~30/31~40/41~45",
    )
    sp.add_argument("--no-filter", action="store_true", help="통계 필터 끄기")
    sp.add_argument("--seed", type=int, help="난수 시드 (재현용)")
    sp.set_defaults(func=cmd_recommend)

    sp = sub.add_parser("backtest", help="전략이 무작위보다 나은지 검증")
    sp.add_argument("-s", "--strategy", default="all",
                    choices=["all", *STRATEGIES], help="검증할 전략 (기본 all)")
    sp.add_argument("-d", "--test-draws", type=int, default=50,
                    help="검증할 최근 회차 수 (기본 50)")
    sp.add_argument("-t", "--tickets", type=int, default=10,
                    help="회차당 생성 조합 수 (기본 10)")
    sp.add_argument("-r", "--recent", type=int, default=50, help="가중치 기준 회차 수")
    sp.add_argument("-i", "--intensity", type=float, default=1.0, help="통계 반영 강도")
    sp.add_argument("--no-filter", action="store_true", help="통계 필터 끄기")
    sp.add_argument("--seed", type=int, default=42, help="난수 시드 (기본 42)")
    sp.set_defaults(func=cmd_backtest)

    sp = sub.add_parser("check", help="내 번호 채점")
    sp.add_argument("numbers", nargs="+", help="번호 6개 (예: 3 8 15 22 34 41)")
    sp.add_argument("--draw", type=int, help="채점할 회차 (기본: 최신)")
    sp.set_defaults(func=cmd_check)

    sp = sub.add_parser("strategies", help="전략 목록 보기")
    sp.set_defaults(func=cmd_strategies)

    return p


def main(argv: list[str] | None = None) -> int:
    display.init_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.no_color:
        display.set_color(False)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except DataError as exc:
        print(f"\n[데이터 오류] {exc}")
        return 2
    except KeyboardInterrupt:
        print("\n중단했습니다.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
