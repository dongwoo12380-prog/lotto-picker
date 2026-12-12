"""역대 로또 당첨번호 수집 및 로컬 캐시 관리.

데이터 출처
  1) 동행복권 공식 JSON API (기본)
  2) 공개 미러 저장소 (공식 API가 점검/간소화 페이지일 때 폴백)

수집한 회차는 data/lotto_history.csv 에 캐시되며, 이후에는 새 회차만 내려받는다.
"""

from __future__ import annotations

import csv
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

# 1회차 추첨일 (2002-12-07, 토요일). 이후 매주 토요일 추첨.
FIRST_DRAW_DATE = date(2002, 12, 7)
FIRST_DRAW_NO = 1

OFFICIAL_URL = "https://www.dhlottery.co.kr/common.do?method=getLottoNumber&drwNo={no}"
MIRROR_ONE_URL = "https://smok95.github.io/lotto/results/{no}.json"
MIRROR_ALL_URL = "https://smok95.github.io/lotto/results/all.json"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CSV_PATH = DATA_DIR / "lotto_history.csv"
CSV_FIELDS = ["draw_no", "draw_date", "n1", "n2", "n3", "n4", "n5", "n6", "bonus"]


class DataError(RuntimeError):
    """데이터 수집 실패."""


@dataclass(frozen=True)
class Draw:
    """한 회차의 추첨 결과."""

    draw_no: int
    draw_date: date
    numbers: tuple[int, ...]  # 오름차순 6개
    bonus: int

    @property
    def number_set(self) -> frozenset[int]:
        return frozenset(self.numbers)

    def to_row(self) -> dict[str, str]:
        return {
            "draw_no": str(self.draw_no),
            "draw_date": self.draw_date.isoformat(),
            **{f"n{i + 1}": str(v) for i, v in enumerate(self.numbers)},
            "bonus": str(self.bonus),
        }

    @classmethod
    def from_row(cls, row: dict[str, str]) -> "Draw":
        nums = tuple(int(row[f"n{i}"]) for i in range(1, 7))
        return cls(
            draw_no=int(row["draw_no"]),
            draw_date=date.fromisoformat(row["draw_date"]),
            numbers=tuple(sorted(nums)),
            bonus=int(row["bonus"]),
        )


# --------------------------------------------------------------------------
# 회차 번호 추정
# --------------------------------------------------------------------------

def draw_date_of(draw_no: int) -> date:
    """회차 번호 -> 추첨일(토요일)."""
    return FIRST_DRAW_DATE + timedelta(weeks=draw_no - FIRST_DRAW_NO)


def latest_expected_draw_no(now: datetime | None = None) -> int:
    """현재 시점 기준으로 이미 추첨이 끝났을 최신 회차 번호(추정).

    추첨은 매주 토요일 20:45경. 아직 추첨 전이면 직전 회차를 반환한다.
    """
    now = now or datetime.now()
    today = now.date()
    weeks = (today - FIRST_DRAW_DATE).days // 7
    no = FIRST_DRAW_NO + weeks
    # 이번 주 토요일 추첨이 아직 끝나지 않았으면 한 회차 뒤로.
    if draw_date_of(no) > today:
        no -= 1
    elif draw_date_of(no) == today and (now.hour, now.minute) < (21, 0):
        no -= 1
    return max(no, FIRST_DRAW_NO)


# --------------------------------------------------------------------------
# 원격 조회
# --------------------------------------------------------------------------

def _get(url: str, timeout: float = 15.0) -> bytes:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _fetch_official(draw_no: int) -> Draw | None:
    """동행복권 공식 API. 실패하면 None."""
    try:
        raw = _get(OFFICIAL_URL.format(no=draw_no))
    except (urllib.error.URLError, OSError):
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        # 점검/간소화 HTML 페이지가 내려온 경우
        return None
    if payload.get("returnValue") != "success":
        return None
    try:
        numbers = tuple(sorted(int(payload[f"drwtNo{i}"]) for i in range(1, 7)))
        return Draw(
            draw_no=int(payload["drwNo"]),
            draw_date=date.fromisoformat(payload["drwNoDate"]),
            numbers=numbers,
            bonus=int(payload["bnusNo"]),
        )
    except (KeyError, ValueError):
        return None


def _parse_mirror(item: dict) -> Draw | None:
    try:
        numbers = tuple(sorted(int(v) for v in item["numbers"]))
        if len(numbers) != 6:
            return None
        return Draw(
            draw_no=int(item["draw_no"]),
            draw_date=datetime.fromisoformat(
                item["date"].replace("Z", "+00:00")
            ).date(),
            numbers=numbers,
            bonus=int(item["bonus_no"]),
        )
    except (KeyError, ValueError, TypeError):
        return None


def _fetch_mirror(draw_no: int) -> Draw | None:
    try:
        raw = _get(MIRROR_ONE_URL.format(no=draw_no))
        return _parse_mirror(json.loads(raw.decode("utf-8")))
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        return None


def _fetch_mirror_all() -> list[Draw]:
    """미러의 전체 회차 일괄 조회 (최초 1회 대량 수집용)."""
    try:
        raw = _get(MIRROR_ALL_URL, timeout=40.0)
        items = json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        raise DataError(f"미러 전체 데이터를 받지 못했습니다: {exc}") from exc
    draws = [d for d in (_parse_mirror(it) for it in items) if d is not None]
    draws.sort(key=lambda d: d.draw_no)
    return draws


def fetch_draw(draw_no: int) -> Draw | None:
    """한 회차 조회. 공식 API 우선, 실패 시 미러."""
    return _fetch_official(draw_no) or _fetch_mirror(draw_no)


# --------------------------------------------------------------------------
# 캐시 입출력
# --------------------------------------------------------------------------

def load_cache(path: Path = CSV_PATH) -> list[Draw]:
    if not path.exists():
        return []
    draws: list[Draw] = []
    with path.open("r", encoding="utf-8", newline="") as fp:
        for row in csv.DictReader(fp):
            try:
                draws.append(Draw.from_row(row))
            except (KeyError, ValueError):
                continue
    draws.sort(key=lambda d: d.draw_no)
    return draws


def save_cache(draws: list[Draw], path: Path = CSV_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for d in sorted(draws, key=lambda x: x.draw_no):
            writer.writerow(d.to_row())
    tmp.replace(path)


# --------------------------------------------------------------------------
# 공개 API
# --------------------------------------------------------------------------

def load_history(
    *,
    update: bool = True,
    path: Path = CSV_PATH,
    verbose: bool = True,
    max_new: int = 60,
) -> list[Draw]:
    """캐시를 읽고, 필요하면 최신 회차까지 갱신한 뒤 전체 이력을 돌려준다.

    max_new: 한 번에 개별 조회할 최대 회차 수. 이보다 많이 밀려 있으면
             미러 일괄 조회로 대체한다.
    """
    draws = load_cache(path)
    if not update:
        if not draws:
            raise DataError(
                "저장된 데이터가 없습니다. 먼저 `python main.py update` 를 실행하세요."
            )
        return draws

    target = latest_expected_draw_no()
    have = {d.draw_no for d in draws}
    missing = [n for n in range(FIRST_DRAW_NO, target + 1) if n not in have]

    if not missing:
        if verbose:
            print(f"  데이터 최신 상태 (1~{target}회차, 총 {len(draws)}건)")
        return draws

    if len(missing) > max_new:
        if verbose:
            print(f"  전체 이력 일괄 수집 중... (미보유 {len(missing)}회차)")
        fetched = _fetch_mirror_all()
        merged = {d.draw_no: d for d in draws}
        merged.update({d.draw_no: d for d in fetched})
        draws = sorted(merged.values(), key=lambda d: d.draw_no)
        have = {d.draw_no for d in draws}
        missing = [n for n in range(FIRST_DRAW_NO, target + 1) if n not in have]

    added = 0
    for no in missing:
        drew = fetch_draw(no)
        if drew is None:
            if verbose and no <= target:
                print(f"  {no}회차 조회 실패 (건너뜀)")
            continue
        draws.append(drew)
        added += 1
        if verbose:
            nums = " ".join(f"{n:2d}" for n in drew.numbers)
            print(f"  + {no}회차 ({drew.draw_date}) {nums} + {drew.bonus}")

    draws.sort(key=lambda d: d.draw_no)
    if not draws:
        raise DataError("당첨번호 데이터를 한 건도 받지 못했습니다. 네트워크를 확인하세요.")

    save_cache(draws, path)
    if verbose:
        print(f"  갱신 완료: {added}건 추가, 총 {len(draws)}회차 보유")
    return draws
