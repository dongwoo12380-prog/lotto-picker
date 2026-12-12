"""로또 분석 & 추천 — 로컬 웹 UI 서버.

표준 라이브러리 http.server 만 사용한다. 분석/추천 로직은 CLI와 동일한
lotto_picker 패키지를 그대로 재사용한다.

실행:
    python webapp.py                 # http://127.0.0.1:8000
    python webapp.py --port 5000
    python webapp.py --offline       # 네트워크 갱신 없이 캐시만 사용
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import threading
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from lotto_picker.analysis import BAND_MODE_LABELS, BAND_MODES, analyze, bands_of
from lotto_picker.api import (
    check_payload,
    draw_payload,
    filters_payload,
    stats_payload,
    ticket_payload,
)
from lotto_picker.backtest import RANDOM_EXPECTED_MATCHES, run_backtest
from lotto_picker.data import DataError, load_history
from lotto_picker.recommend import STRATEGIES, Filters, Recommender

WEB_DIR = Path(__file__).resolve().parent / "web"


def _init_console() -> None:
    """콘솔이 한글을 깨뜨리지 않도록 UTF-8 출력으로 맞춘다.

    런처(.bat)가 chcp 65001 로 콘솔을 UTF-8 로 바꿔 두므로, 파이썬 쪽도
    UTF-8 로 내보내야 한다. 리다이렉트된 스트림에서는 조용히 넘어간다.
    """
    import sys

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _wait_before_exit() -> None:
    """더블클릭 실행 시 오류 메시지를 읽을 수 있도록 잠시 멈춘다."""
    import sys

    if sys.stdin is not None and sys.stdin.isatty():
        try:
            input("\n  Enter 키를 누르면 창이 닫힙니다... ")
        except (EOFError, KeyboardInterrupt):
            pass


class BadRequest(ValueError):
    """400으로 내보낼 사용자 입력 오류."""


# --------------------------------------------------------------------------
# 애플리케이션 상태 (데이터 + 분석 캐시)
# --------------------------------------------------------------------------

class Store:
    """당첨번호 이력과 분석 결과를 메모리에 유지한다."""

    def __init__(self, *, offline: bool = False):
        self._lock = threading.Lock()
        self.offline = offline
        self._draws: list = []
        self._cache: dict[tuple[int, int], object] = {}

    def load(self, *, update: bool | None = None) -> None:
        do_update = (not self.offline) if update is None else update
        draws = load_history(update=do_update, verbose=True)
        with self._lock:
            self._draws = draws
            self._cache.clear()

    @property
    def draws(self) -> list:
        with self._lock:
            return self._draws

    def stats(self, recent_n: int):
        draws = self.draws
        key = (draws[-1].draw_no, recent_n)
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None:
            return cached
        st = analyze(draws, recent_n=recent_n)
        with self._lock:
            self._cache[key] = st
        return st


STORE: Store | None = None


# --------------------------------------------------------------------------
# 쿼리 파라미터 도우미
# --------------------------------------------------------------------------

def q_int(qs: dict, name: str, default: int, lo: int, hi: int) -> int:
    raw = qs.get(name, [None])[0]
    if raw in (None, ""):
        return default
    try:
        v = int(raw)
    except ValueError:
        raise BadRequest(f"{name} 값이 정수가 아닙니다: {raw!r}")
    return max(lo, min(hi, v))


def q_float(qs: dict, name: str, default: float, lo: float, hi: float) -> float:
    raw = qs.get(name, [None])[0]
    if raw in (None, ""):
        return default
    try:
        v = float(raw)
    except ValueError:
        raise BadRequest(f"{name} 값이 숫자가 아닙니다: {raw!r}")
    return max(lo, min(hi, v))


def q_bool(qs: dict, name: str, default: bool = False) -> bool:
    raw = qs.get(name, [None])[0]
    if raw is None:
        return default
    return raw.lower() in ("1", "true", "yes", "on")


def q_numbers(qs: dict, name: str) -> set[int]:
    raw = qs.get(name, [""])[0]
    out: set[int] = set()
    for part in unquote(raw).replace(",", " ").split():
        try:
            n = int(part)
        except ValueError:
            raise BadRequest(f"{name}에 숫자가 아닌 값이 있습니다: {part!r}")
        if not 1 <= n <= 45:
            raise BadRequest(f"{name}의 번호는 1~45 범위여야 합니다: {n}")
        out.add(n)
    return out


# --------------------------------------------------------------------------
# 엔드포인트
# --------------------------------------------------------------------------

def api_meta(qs: dict) -> dict:
    draws = STORE.draws
    last = draws[-1]
    return {
        "strategies": [{"id": k, "label": v} for k, v in STRATEGIES.items()],
        "band_modes": [
            {
                "id": mode,
                "label": BAND_MODE_LABELS[mode],
                "bands": [
                    {"label": label, "lo": lo, "hi": hi} for label, lo, hi in bands
                ],
            }
            for mode, bands in BAND_MODES.items()
        ],
        "first_draw_no": draws[0].draw_no,
        "last_draw": draw_payload(last),
        "total_draws": len(draws),
        "offline": STORE.offline,
    }


def api_draws(qs: dict) -> dict:
    draws = STORE.draws
    no = qs.get("draw", [None])[0]
    if no:
        target = next((d for d in draws if d.draw_no == int(no)), None)
        if target is None:
            raise BadRequest(f"{no}회차 데이터가 없습니다.")
        return {"draws": [draw_payload(target)]}
    limit = q_int(qs, "limit", 20, 1, 500)
    return {"draws": [draw_payload(d) for d in draws[-limit:][::-1]]}


def api_analyze(qs: dict) -> dict:
    recent = q_int(qs, "recent", 50, 1, 2000)
    top = q_int(qs, "top", 10, 3, 45)
    st = STORE.stats(recent)
    return stats_payload(st, top_k=top)


def api_recommend(qs: dict) -> dict:
    strategy = qs.get("strategy", ["balanced"])[0]
    if strategy not in STRATEGIES:
        raise BadRequest(f"알 수 없는 전략입니다: {strategy}")

    count = q_int(qs, "count", 5, 1, 50)
    recent = q_int(qs, "recent", 50, 1, 2000)
    intensity = q_float(qs, "intensity", 1.0, 0.0, 2.0)
    coverage = q_float(qs, "coverage", 0.80, 0.30, 1.0)
    use_filters = not q_bool(qs, "no_filter", False)
    include = q_numbers(qs, "include")
    exclude = q_numbers(qs, "exclude")
    seed_raw = qs.get("seed", [""])[0]
    seed = int(seed_raw) if seed_raw.strip() else None

    band_mode = qs.get("band_mode", ["decade"])[0]
    if band_mode not in BAND_MODES:
        raise BadRequest(f"알 수 없는 구간 방식입니다: {band_mode}")
    sections_raw = qs.get("sections", [""])[0].strip()
    quota = None
    if sections_raw:
        try:
            quota = [int(v) for v in sections_raw.replace(",", " ").split()]
        except ValueError:
            raise BadRequest(f"구간별 개수는 정수여야 합니다: {sections_raw!r}")

    if include & exclude:
        raise BadRequest(
            f"고정수와 제외수가 겹칩니다: {sorted(include & exclude)}"
        )
    if len(include) > 6:
        raise BadRequest("고정 번호는 최대 6개까지 지정할 수 있습니다.")
    if 45 - len(exclude) < 6:
        raise BadRequest("제외 번호가 너무 많아 6개를 뽑을 수 없습니다.")

    draws = STORE.draws
    st = STORE.stats(recent)
    filters = Filters.from_stats(st, coverage=coverage)
    if not use_filters:
        filters = Filters(
            sum_min=21, sum_max=255, odd_min=0, odd_max=6,
            max_consecutive_pairs=5, min_section_spread=1, min_ac=0,
            max_overlap_last=6, exclude_past_winners=False,
        )

    rec = Recommender(draws, st, filters=filters, seed=seed)
    try:
        tickets = rec.generate(
            count=count,
            strategy=strategy,
            intensity=intensity,
            apply_filters=use_filters,
            include=include,
            exclude=exclude,
            section_quota=quota,
            band_mode=band_mode,
        )
    except ValueError as exc:
        raise BadRequest(str(exc))

    bands = bands_of(band_mode)
    return {
        "tickets": [ticket_payload(t) for t in tickets],
        "strategy": strategy,
        "strategy_label": STRATEGIES[strategy],
        "filters": filters_payload(rec.effective_filters),
        "filters_applied": use_filters,
        "recent_n": st.recent_n,
        "last_draw_no": st.last_draw_no,
        "include": sorted(include),
        "exclude": sorted(exclude),
        "band_mode": band_mode,
        "band_mode_label": BAND_MODE_LABELS[band_mode],
        "sections": (
            None if quota is None
            else [
                {"label": label, "count": q}
                for (label, _, _), q in zip(bands, quota)
            ]
        ),
        "relaxed_count": rec.relaxed_count,
    }


def api_check(qs: dict) -> dict:
    picked = q_numbers(qs, "numbers")
    if len(picked) != 6:
        raise BadRequest(f"서로 다른 번호 6개가 필요합니다 (현재 {len(picked)}개).")
    draws = STORE.draws
    no = qs.get("draw", [""])[0]
    if no.strip():
        target = next((d for d in draws if d.draw_no == int(no)), None)
        if target is None:
            raise BadRequest(f"{no}회차 데이터가 없습니다.")
    else:
        target = draws[-1]
    return check_payload(tuple(sorted(picked)), target)


def api_backtest(qs: dict) -> dict:
    draws = STORE.draws
    strategy = qs.get("strategy", ["all"])[0]
    names = list(STRATEGIES) if strategy == "all" else [strategy]
    if strategy != "all" and strategy not in STRATEGIES:
        raise BadRequest(f"알 수 없는 전략입니다: {strategy}")

    test_draws = q_int(qs, "test_draws", 30, 5, 200)
    tickets = q_int(qs, "tickets", 10, 1, 50)
    recent = q_int(qs, "recent", 50, 1, 2000)
    intensity = q_float(qs, "intensity", 1.0, 0.0, 2.0)
    seed = q_int(qs, "seed", 42, 0, 10**9)

    rows = []
    for name in names:
        res = run_backtest(
            draws, name,
            test_draws=test_draws, tickets_per_draw=tickets,
            recent_n=recent, intensity=intensity, seed=seed,
        )
        dist = res.match_dist
        rows.append({
            "strategy": name,
            "label": STRATEGIES[name],
            "mean_matches": round(res.mean_matches, 3),
            "delta": round(res.mean_matches - RANDOM_EXPECTED_MATCHES, 3),
            "z": round(res.z_score, 2),
            "tickets": res.total_tickets,
            "m3": sum(c for k, c in dist.items() if k >= 3),
            "m4": sum(c for k, c in dist.items() if k >= 4),
            "m5": sum(c for k, c in dist.items() if k >= 5),
            "win_rate": round(res.win_rate * 100, 2),
        })
    return {
        "rows": rows,
        "baseline": round(RANDOM_EXPECTED_MATCHES, 3),
        "test_draws": test_draws,
        "tickets_per_draw": tickets,
    }


def api_update(qs: dict) -> dict:
    before = STORE.draws[-1].draw_no if STORE.draws else 0
    STORE.load(update=True)
    last = STORE.draws[-1]
    return {
        "added": last.draw_no - before,
        "last_draw": draw_payload(last),
        "total_draws": len(STORE.draws),
    }


ROUTES = {
    "/api/meta": api_meta,
    "/api/draws": api_draws,
    "/api/analyze": api_analyze,
    "/api/recommend": api_recommend,
    "/api/check": api_check,
    "/api/backtest": api_backtest,
    "/api/update": api_update,
}


# --------------------------------------------------------------------------
# HTTP 핸들러
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "LottoPicker/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # 접속 로그 간소화
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)

    # --- 응답 도우미 ---------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    # --- 정적 파일 -------------------------------------------------------
    def _serve_static(self, path: str) -> None:
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB_DIR / rel).resolve()
        # 디렉터리 탈출 방지
        if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
            self._json(HTTPStatus.NOT_FOUND, {"error": "찾을 수 없는 경로입니다."})
            return
        ctype, _ = mimetypes.guess_type(str(target))
        ctype = ctype or "application/octet-stream"
        if ctype.startswith("text/") or ctype in (
            "application/javascript", "application/json"
        ):
            ctype += "; charset=utf-8"
        self._send(HTTPStatus.OK, target.read_bytes(), ctype)

    # --- 라우팅 -----------------------------------------------------------
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        handler = ROUTES.get(parsed.path)
        if handler is None:
            self._serve_static(parsed.path)
            return
        qs = parse_qs(parsed.query, keep_blank_values=True)
        try:
            self._json(HTTPStatus.OK, handler(qs))
        except BadRequest as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except (ValueError, KeyError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except DataError as exc:
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)})
        except Exception:
            traceback.print_exc()
            self._json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "서버 내부 오류가 발생했습니다. 콘솔 로그를 확인하세요."},
            )

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_POST(self) -> None:  # /api/update 는 POST 로도 허용
        self.do_GET()


# --------------------------------------------------------------------------
# 진입점
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    global STORE

    p = argparse.ArgumentParser(description="로또 분석 & 추천 웹 UI")
    p.add_argument("--host", default="127.0.0.1", help="바인딩 주소 (기본 127.0.0.1)")
    p.add_argument("--port", type=int, default=8000, help="포트 (기본 8000)")
    p.add_argument("--offline", action="store_true",
                   help="네트워크 갱신 없이 저장된 데이터만 사용")
    p.add_argument("--no-browser", action="store_true", help="브라우저 자동 실행 안 함")
    args = p.parse_args(argv)

    _init_console()
    print("=" * 52)
    print("   로또 6/45 분석 & 추천")
    print("=" * 52)

    STORE = Store(offline=args.offline)
    print("\n데이터 확인 중...")
    try:
        STORE.load()
    except DataError as exc:
        print(f"\n  [데이터 오류] {exc}")
        _wait_before_exit()
        return 2

    last = STORE.draws[-1]
    url = f"http://{args.host}:{args.port}/"
    print(f"  보유 데이터: 1~{last.draw_no}회차 (최신 {last.draw_date})")

    try:
        httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError as exc:
        print(f"\n  [오류] {args.port}번 포트를 열 수 없습니다: {exc}")
        print("  이미 서버가 실행 중일 수 있습니다. 브라우저에서 아래 주소를 먼저 확인해 보세요.")
        print(f"    {url}")
        print("  그래도 안 되면 다른 포트로 실행하세요:  python webapp.py --port 8001")
        _wait_before_exit()
        return 1

    print(f"\n  서버 주소 → {url}")
    print("  브라우저가 자동으로 열립니다.\n")
    print("  " + "-" * 50)
    print("   [중요] 사용하는 동안 이 창을 닫지 마세요.")
    print("          끝낼 때는 이 창에서 Ctrl+C 를 누르세요.")
    print("  " + "-" * 50 + "\n")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 종료합니다.")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
