import unittest

import gi

gi.require_version("GtkSource", "4")
from gi.repository import GtkSource  # noqa: E402

from markdown_preview.theme import (  # noqa: E402
    ThemeManager,
    build_pygments_css,
    is_dark_color,
    normalize_hex_color,
    parse_pango_font,
    resolve_palette,
)


class TestThemeEngine(unittest.TestCase):
    def test_normalize_hex_color(self) -> None:
        self.assertEqual(normalize_hex_color("#ABC"), "#aabbcc")
        self.assertEqual(normalize_hex_color("#123456"), "#123456")
        self.assertEqual(normalize_hex_color("rgb(255, 0, 128)"), "#ff0080")
        self.assertIsNone(normalize_hex_color("#rgba(18,20,21,0.005)"))
        self.assertIsNone(normalize_hex_color(None))

    def test_parse_pango_font(self) -> None:
        family, size = parse_pango_font("Ubuntu Mono 12")
        self.assertIn("Ubuntu Mono", family)
        self.assertEqual(size, "15px")

    def test_dark_and_light_schemes_resolve_distinct_palettes(self) -> None:
        ssm = GtkSource.StyleSchemeManager.get_default()
        oblivion = ssm.get_scheme("oblivion")
        kate = ssm.get_scheme("kate")
        xed_default = ssm.get_scheme("xed")

        self.assertIsNotNone(oblivion)
        self.assertIsNotNone(kate)
        self.assertIsNotNone(xed_default)

        dark_pal = resolve_palette(oblivion)
        light_pal = resolve_palette(kate)
        xed_dark_gtk_pal = resolve_palette(xed_default, prefer_dark=True)

        self.assertTrue(is_dark_color(dark_pal.bg))
        self.assertFalse(is_dark_color(light_pal.bg))
        self.assertTrue(is_dark_color(xed_dark_gtk_pal.bg))
        self.assertFalse(is_dark_color(xed_dark_gtk_pal.fg))

    def test_pygments_css_generated_from_gtksource_scheme(self) -> None:
        ssm = GtkSource.StyleSchemeManager.get_default()
        solarized_dark = ssm.get_scheme("solarized-dark")
        css = build_pygments_css(solarized_dark, default_fg="#93a1a1", default_bg="#002b36")
        self.assertIn(".markdown-body .code-block .highlight", css)
        self.assertIn("color:", css)

    def test_theme_manager_builds_complete_css(self) -> None:
        tm = ThemeManager()
        css = tm.build_theme_css()
        self.assertIn("--md-bg:", css)
        self.assertIn("--md-mono-font:", css)
        self.assertIn(".highlight", css)


if __name__ == "__main__":
    unittest.main()
