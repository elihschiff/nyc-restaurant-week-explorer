import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from menus import season  # noqa: E402


class SeasonTest(unittest.TestCase):
    def test_reads_the_season(self):
        for text, expected in {
            "NYC Restaurant Week Winter 2027": "Winter 2027",
            "WINTER\nRESTAURANT WEEK 2027": "Winter 2027",
            "Summer Restaurant Week ’26": "Summer 2026",
            "2027 Winter Restaurant Week": "Winter 2027",
            "January 19 - February 11, 2027": "Winter 2027",
            "Jul 20 to Aug 16, 2026": "Summer 2026",
            "Restaurant Week dinner $60": None,
            "Our winter squash soup, $27": None,
            "Barolo 2027": None,
        }.items():
            self.assertEqual(season.find(text), expected, text)

    def test_the_newest_season_wins(self):
        self.assertEqual(season.find("Summer 2026 menu, updated for Winter 2027"), "Winter 2027")


if __name__ == "__main__":
    unittest.main()
