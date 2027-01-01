"""Check the dimensions of committed WinUI assets without an image processing dependency."""

from __future__ import annotations

import struct
from pathlib import Path

ASSET_DIR = Path(__file__).resolve().parents[1] / "native" / "LightNovelSelector.WinUI" / "Assets"
PNG_SIZES = {
    "LockScreenLogo.scale-200.png": (48, 48),
    "SplashScreen.scale-200.png": (1240, 600),
    "Square150x150Logo.scale-200.png": (300, 300),
    "Square44x44Logo.scale-200.png": (88, 88),
    "Square44x44Logo.targetsize-24_altform-unplated.png": (24, 24),
    "Square44x44Logo.targetsize-48_altform-lightunplated.png": (48, 48),
    "StoreLogo.png": (50, 50),
    "Wide310x150Logo.scale-200.png": (620, 300),
}
ICON_SIZES = {16, 20, 24, 32, 40, 48, 64, 128, 256}


def check_png(data: bytes, name: str, size: tuple[int, int]) -> None:
    if not data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") or not data.endswith(b"\0\0\0\0IEND\xaeB\x60\x82"):
        raise ValueError(f"{name}: missing PNG header or end marker")
    if struct.unpack_from(">II", data, 16) != size:
        raise ValueError(f"{name}: expected size {size}")


def check_icon(data: bytes) -> None:
    count = len(ICON_SIZES)
    if len(data) < 6 + count * 16 or struct.unpack_from("<HHH", data) != (0, 1, count):
        raise ValueError("AppIcon.ico: invalid icon directory")
    remaining = ICON_SIZES.copy()
    for index in range(count):
        width, height, length, offset = struct.unpack_from("<BB6xII", data, 6 + index * 16)
        size = width or 256
        if width != height or size not in remaining or offset < 6 + count * 16 or offset + length > len(data):
            raise ValueError(f"AppIcon.ico: invalid entry {index}")
        check_png(data[offset : offset + length], f"AppIcon.ico ({size}px)", (size, size))
        remaining.remove(size)


def verify_assets(directory: Path) -> None:
    for name, size in PNG_SIZES.items():
        check_png((directory / name).read_bytes(), name, size)
    check_icon((directory / "AppIcon.ico").read_bytes())


if __name__ == "__main__":
    verify_assets(ASSET_DIR)
