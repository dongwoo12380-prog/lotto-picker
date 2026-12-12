"""당첨번호 캐시(CSV)를 정적 웹앱이 읽을 JSON으로 내보낸다.

docs/ 는 GitHub Pages 로 서비스되는 정적 웹앱이고, 서버가 없으므로
전체 당첨번호를 하나의 JSON 파일로 구워 넣는다.

실행:
    python tools/export_static.py            # 캐시를 그대로 내보내기
    python tools/export_static.py --update   # 최신 회차를 받아 온 뒤 내보내기
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from lotto_picker.data import DataError, load_history  # noqa: E402

OUT_PATH = ROOT / "docs" / "data" / "draws.json"


def export(update: bool) -> int:
    try:
        draws = load_history(update=update, verbose=True)
    except DataError as exc:
        print(f"[데이터 오류] {exc}")
        return 2

    payload = {
        "generated": date.today().isoformat(),
        "first_draw_no": draws[0].draw_no,
        "last_draw_no": draws[-1].draw_no,
        "count": len(draws),
        # [회차, 날짜, n1..n6, 보너스] — 배열로 두어 용량을 줄인다
        "draws": [
            [d.draw_no, d.draw_date.isoformat(), *d.numbers, d.bonus] for d in draws
        ],
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    size_kb = OUT_PATH.stat().st_size / 1024
    print(
        f"  내보내기 완료: {OUT_PATH.relative_to(ROOT)} "
        f"({payload['count']}회차, {payload['first_draw_no']}~{payload['last_draw_no']}, "
        f"{size_kb:.1f} KB)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="정적 웹앱용 당첨번호 JSON 내보내기")
    p.add_argument(
        "--update", action="store_true",
        help="내보내기 전에 최신 회차를 먼저 받아 온다",
    )
    args = p.parse_args(argv)
    return export(args.update)


if __name__ == "__main__":
    raise SystemExit(main())
