import tempfile
import unittest
from pathlib import Path

from autoclicker import themes


class ThemeTests(unittest.TestCase):
    def test_builtin_themes(self):
        self.assertEqual(len(themes.theme_names()), 6)
        for name in themes.theme_names():
            self.assertEqual(themes.make_theme(name)["name"], name)

    def test_round_trip(self):
        theme = themes.make_theme("Midnight")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "midnight.akpt"
            themes.save_theme(theme, path)
            loaded = themes.load_theme(path)
        self.assertEqual(loaded["colors"]["accent"], "#64a8ff")

    def test_modified_theme_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "broken.akpt"
            themes.save_theme(themes.make_theme("Ocean"), path)
            data = bytearray(path.read_bytes())
            data[12] ^= 1
            path.write_bytes(data)
            with self.assertRaises(themes.ThemeFormatError):
                themes.load_theme(path)

    def test_invalid_color_rejected(self):
        theme = themes.make_theme("Forest")
        theme["colors"]["accent"] = "blue"
        with self.assertRaises(themes.ThemeFormatError):
            themes.validate_theme(theme)


class ContrastTests(unittest.TestCase):
    """WCAG ratios pinned to hand-computed values, not to "a number came back"."""

    def test_black_on_white_is_the_maximum(self):
        self.assertEqual(themes.contrast_ratio("#000000", "#ffffff"), 21.0)

    def test_a_colour_against_itself_is_the_minimum(self):
        self.assertEqual(themes.contrast_ratio("#4a90d9", "#4a90d9"), 1.0)

    def test_primaries_use_the_luminance_coefficients(self):
        # 0.7152 + 0.05 / 0.05 = 15.304 for green, 0.2126 -> 5.252 for red,
        # 0.0722 -> 2.444 for blue. A brightness average would return one
        # number for all three.
        self.assertAlmostEqual(
            themes.contrast_ratio("#00ff00", "#000000"), 15.304, places=3
        )
        self.assertAlmostEqual(
            themes.contrast_ratio("#ff0000", "#000000"), 5.252, places=3
        )
        self.assertAlmostEqual(
            themes.contrast_ratio("#0000ff", "#000000"), 2.444, places=3
        )

    def test_greys_linearise_on_the_srgb_curve(self):
        # 0x77 -> 0.18447 relative luminance, so (1.05) / 0.23447 = 4.4781 on
        # white; 0x76 -> 0.18116 and 4.5422. Both need the 2.4 power curve: a
        # straight 255 division would give 4.58 and 4.64.
        self.assertAlmostEqual(
            themes.contrast_ratio("#777777", "#ffffff"), 4.4781, places=3
        )
        self.assertAlmostEqual(
            themes.contrast_ratio("#767676", "#ffffff"), 4.5422, places=3
        )

    def test_the_ratio_is_symmetric(self):
        self.assertEqual(
            themes.contrast_ratio("#191c24", "#f4f6fa"),
            themes.contrast_ratio("#f4f6fa", "#191c24"),
        )

    def test_an_unreadable_colour_is_rejected(self):
        with self.assertRaises(themes.ThemeFormatError):
            themes.contrast_ratio("#12345", "#ffffff")

    def test_all_six_built_in_themes_pass(self):
        for name in themes.theme_names():
            with self.subTest(theme=name):
                self.assertEqual(themes.contrast_warnings(themes.make_theme(name)), [])

    def test_a_low_contrast_theme_returns_the_offending_pair(self):
        theme = themes.make_theme("Classic Gray")
        theme["colors"]["text"] = "#1b1e26"
        theme["colors"]["panel"] = "#191c24"

        warnings = themes.contrast_warnings(theme)

        self.assertEqual(len(warnings), 1)
        warning = warnings[0]
        self.assertEqual(warning["foreground"], "text")
        self.assertEqual(warning["background"], "panel")
        self.assertEqual(warning["label"], "panel and card text")
        self.assertEqual(warning["foreground_color"], "#1b1e26")
        self.assertEqual(warning["background_color"], "#191c24")
        self.assertEqual(warning["required"], 4.5)
        self.assertAlmostEqual(warning["ratio"], 1.0222, places=3)

    def test_two_failing_pairs_come_back_worst_first(self):
        theme = themes.make_theme("Classic Gray")
        theme["colors"]["text"] = "#191c24"
        theme["colors"]["panel"] = "#141720"
        theme["colors"]["window"] = "#2c3240"

        warnings = themes.contrast_warnings(theme)

        self.assertEqual(
            [(warning["background"]) for warning in warnings], ["panel", "window"]
        )
        self.assertLess(warnings[0]["ratio"], warnings[1]["ratio"])

    def test_the_check_covers_the_body_text_pairs_only(self):
        theme = themes.make_theme("Midnight")
        theme["colors"]["muted_text"] = "#14171e"

        self.assertEqual(themes.contrast_warnings(theme), [])

    def test_the_message_names_the_pair_its_colours_and_its_ratio(self):
        theme = themes.make_theme("Classic Gray")
        theme["name"] = "Dim"
        theme["colors"]["text"] = "#1b1e26"
        theme["colors"]["panel"] = "#191c24"

        message = themes.contrast_warning_message(theme, themes.contrast_warnings(theme))

        self.assertIn("Theme 'Dim' would be hard to read.", message)
        self.assertIn("panel and card text", message)
        self.assertIn("text #1b1e26 on panel #191c24", message)
        self.assertIn("1.02:1 (needs 4.5:1)", message)
        self.assertTrue(message.endswith("Import it anyway?"))
