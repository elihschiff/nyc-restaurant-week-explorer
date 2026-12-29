import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import update  # noqa: E402

PLACE = {"slug": "a", "name": "A", "mealPrices": {"dinner": [60]}, "reservation": {"partner_id": "1"}}
REVIEW = {"verdict": "book", "season": "Summer 2026", "saving": 20, "savingBasis": "own", "regular": "$80",
          "basis": {"prices": {"dinner": [60]}, "menu": "file1"}}


class UpdateTest(unittest.TestCase):
    def test_a_review_is_flagged_only_when_its_basis_changes(self):
        same = update.review_items({"a": PLACE}, {"a": {"file": "file1"}}, {"a": REVIEW}, [])
        self.assertEqual(same, [])
        menu = update.review_items({"a": PLACE}, {"a": {"file": "file2"}}, {"a": REVIEW}, [])
        price = update.review_items({"a": {**PLACE, "mealPrices": {"dinner": [45]}}}, {}, {"a": REVIEW}, [])
        self.assertIn("new menu", menu[0][2])
        self.assertIn("prices changed", price[0][2])

    def test_worth_booking_needs_a_reason(self):
        bare = {**REVIEW, "saving": None, "savingBasis": "none", "regular": "Not found"}
        self.assertEqual(update.review_items({"a": PLACE}, {}, {"a": bare}, [])[0][0], "review-rule")
        for slug, review in json.loads((ROOT / "reviews.json").read_text("utf-8"))["reviews"].items():
            kinds = [item[0] for item in update.review_items({}, {}, {slug: review}, [])]
            self.assertNotIn("review-rule", kinds, slug)

    def test_working_links_are_not_reported(self):
        link = {"service": "Resy", "url": "u"}
        self.assertEqual(update.booking_items({"a": PLACE}, {"restaurants": {"a": link}, "status": {"a": "confirmed"}}, {}), [])
        gone = update.booking_items({"a": PLACE}, {"restaurants": {"a": link}, "status": {"a": "missing"}}, {})
        self.assertEqual(gone[0][0], "booking")

    def test_the_old_list_is_not_taken_for_a_new_season(self):
        old = {"restaurants": [PLACE, {**PLACE, "slug": "b"}]}
        self.assertTrue(update.same_list(old, old))
        self.assertFalse(update.same_list(old, {"restaurants": [{**PLACE, "slug": "c"}]}))


if __name__ == "__main__":
    unittest.main()
