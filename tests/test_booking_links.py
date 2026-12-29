import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from find_booking_links import booking_links, decide

SITE = "https://example.com/"


class BookingLinksTest(unittest.TestCase):
    def test_the_restaurants_site_beats_an_old_opentable_number(self):
        page = '<a href="https://www.sevenrooms.com/explore/yingtao/reservations/create/search">Book</a>'
        link, _ = decide("Yingtao", "1295479", [(SITE, page)])
        self.assertEqual(link["service"], "SevenRooms")

    def test_a_number_on_the_site_confirms_the_listing(self):
        page = '<script src="https://www.opentable.com/widget/reservation/loader?rid=4321"></script>'
        link, outcome = decide("Example", "4321", [(SITE, page)])
        self.assertEqual((link["service"], outcome), ("OpenTable", "listing confirmed"))

    def test_an_unseen_number_is_not_used(self):
        self.assertIsNone(decide("Example", "4321", [(SITE, "<p>Call to book</p>")])[0])

    def test_signup_pages_and_other_cities_are_ignored(self):
        page = (
            "https://www.sevenrooms.com/explore/sadiesnewyork/subscription "
            "https://resy.com/cities/washington-dc/venues/amelie-dc "
            "https://www.opentable.com/r/ci-siamo-boston-reservations-boston"
        )
        self.assertEqual(booking_links(page), [])


if __name__ == "__main__":
    unittest.main()
