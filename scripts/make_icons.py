"""Draws the Hearth app icons (PNG) for iPhone/iPad home screens, matching static/icon.svg. Stdlib only."""

import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "hearth" / "static"
BG, INK, COPPER = (0x0E, 0x0E, 0x0C), (0xED, 0xEB, 0xE4), (0xE2, 0x77, 0x3D)
# Rectangles on a 64-unit grid: (x, y, w, h, colour), same as icon.svg.
SHAPES = [(6, 6, 14, 3, COPPER), (6, 6, 3, 10, COPPER),
          (18, 18, 6, 28, INK), (40, 18, 6, 28, INK), (24, 29, 16, 6, INK)]


def png(size: int) -> bytes:
    k = size / 64
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            colour = BG
            for sx, sy, sw, sh, c in SHAPES:
                if sx * k <= x < (sx + sw) * k and sy * k <= y < (sy + sh) * k:
                    colour = c
            row += bytes(colour)
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")


if __name__ == "__main__":
    for size in (180, 512):
        (OUT / f"icon-{size}.png").write_bytes(png(size))
        print(f"wrote icon-{size}.png")
