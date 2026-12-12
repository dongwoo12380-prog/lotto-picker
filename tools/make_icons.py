"""PWA 아이콘 PNG 를 생성한다 (외부 라이브러리 없이 zlib 만 사용).

홈 화면에 추가했을 때 쓰일 아이콘으로, 파란 배경 위에 노란 로또 공을 그린다.
maskable 아이콘으로도 쓰이므로 공은 가운데 안전 영역(중앙 80%) 안에 둔다.

실행:  python tools/make_icons.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs"

BG = (47, 111, 237)        # --accent
BALL = (251, 196, 0)       # --ball-1
BALL_SHADE = (214, 162, 0)  # 공 아래쪽 음영
INK = (74, 56, 0)          # 공 위 글자색

SS = 4  # 슈퍼샘플링 배수 (계단 현상 완화)

# 5x7 비트맵 숫자 (4, 5) — "45" 를 공 위에 찍기 위한 최소 글꼴
GLYPHS = {
    "4": [
        "...#.",
        "..##.",
        ".#.#.",
        "#..#.",
        "#####",
        "...#.",
        "...#.",
    ],
    "5": [
        "#####",
        "#....",
        "####.",
        "....#",
        "....#",
        "#...#",
        ".###.",
    ],
}


def _blend(dst: tuple[int, int, int], src: tuple[int, int, int], a: float):
    return tuple(round(d + (s - d) * a) for d, s in zip(dst, src))


def render(size: int) -> bytes:
    """size x size RGBA 픽셀 바이트를 만든다."""
    big = size * SS
    cx = cy = big / 2.0
    radius = big * 0.30          # 공 반지름 (안전 영역 안)

    # 1) 큰 캔버스에 그리기 (RGB, 배경은 불투명)
    rows = []
    for y in range(big):
        row = []
        for x in range(big):
            dx, dy = x - cx + 0.5, y - cy + 0.5
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= radius:
                # 아래쪽으로 갈수록 살짝 어둡게 (입체감)
                t = max(0.0, min(1.0, (dy / radius) * 0.5 + 0.5))
                row.append(_blend(BALL, BALL_SHADE, t * 0.45))
            else:
                row.append(BG)
        rows.append(row)

    # 2) 공 위에 "45" 찍기
    text = "45"
    gw, gh = 5, 7
    gap = 1
    total_w = len(text) * gw + (len(text) - 1) * gap
    # 공 지름의 약 62% 를 글자 높이로
    scale = (radius * 2 * 0.52) / gh
    scale = max(1.0, scale)
    start_x = cx - (total_w * scale) / 2.0
    start_y = cy - (gh * scale) / 2.0

    for ci, ch in enumerate(text):
        glyph = GLYPHS[ch]
        ox = start_x + ci * (gw + gap) * scale
        for gy in range(gh):
            for gx in range(gw):
                if glyph[gy][gx] != "#":
                    continue
                x0 = int(round(ox + gx * scale))
                y0 = int(round(start_y + gy * scale))
                x1 = int(round(ox + (gx + 1) * scale))
                y1 = int(round(start_y + (gy + 1) * scale))
                for yy in range(max(0, y0), min(big, y1)):
                    for xx in range(max(0, x0), min(big, x1)):
                        rows[yy][xx] = INK

    # 3) 다운샘플링 (SS x SS 평균)
    out = bytearray()
    for y in range(size):
        out.append(0)  # 필터 타입 0 (None)
        for x in range(size):
            r = g = b = 0
            for sy in range(SS):
                for sx in range(SS):
                    pr, pg, pb = rows[y * SS + sy][x * SS + sx]
                    r += pr
                    g += pg
                    b += pb
            n = SS * SS
            out += bytes((r // n, g // n, b // n, 255))
    return bytes(out)


def write_png(path: Path, size: int) -> None:
    raw = render(size)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8bit RGBA
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    print(f"  {path.relative_to(ROOT)}  ({size}x{size}, {len(png) / 1024:.1f} KB)")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        write_png(OUT_DIR / f"icon-{size}.png", size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
