"""Regression tests for the shared AURIX visual identity."""

import unittest

from PIL import Image

from aurix.branding import asset_path
from scripts.generate_brand_assets import build_mark


class BrandingAssetTests(unittest.TestCase):
    def test_vector_logo_source_is_in_the_repository(self):
        self.assertTrue(asset_path("aurix-mark.svg").is_file())

    def test_brand_mark_has_a_transparent_outer_canvas(self):
        image = build_mark(256)
        self.assertEqual(image.size, (256, 256))
        self.assertEqual(image.mode, "RGBA")
        self.assertEqual(image.getpixel((0, 0))[3], 0)
        self.assertGreater(image.getpixel((128, 128))[3], 0)

    def test_generated_logo_is_not_a_plain_text_initial(self):
        image = build_mark(128)
        colors = image.getcolors(maxcolors=128 * 128)
        self.assertIsNotNone(colors)
        self.assertGreater(len(colors), 40)


if __name__ == "__main__":
    unittest.main()
