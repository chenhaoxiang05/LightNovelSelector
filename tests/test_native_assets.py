import unittest

from tools.verify_native_assets import ASSET_DIR, check_icon, check_png, verify_assets


class NativeAssetTests(unittest.TestCase):
    def test_committed_assets(self) -> None:
        verify_assets(ASSET_DIR)

    def test_wrong_dimensions_and_truncated_png(self) -> None:
        logo = (ASSET_DIR / "StoreLogo.png").read_bytes()
        with self.assertRaises(ValueError):
            check_png(logo, "StoreLogo.png", (24, 24))
        with self.assertRaises(ValueError):
            check_png(logo[:-1], "StoreLogo.png", (50, 50))

    def test_incomplete_icon_directory_or_payload(self) -> None:
        icon = (ASSET_DIR / "AppIcon.ico").read_bytes()
        for truncated in (icon[:10], icon[:-1]):
            with self.assertRaises(ValueError):
                check_icon(truncated)
