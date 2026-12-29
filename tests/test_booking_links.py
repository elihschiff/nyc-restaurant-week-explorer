import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from find_booking_links import booking_links, decide, settle, still_linked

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


    def test_a_stored_link_is_kept_while_the_site_shows_it(self):
        link = {"service": "Resy", "url": "https://resy.com/cities/new-york-ny/venues/junoon"}
        page = '<a href="https://resy.com/cities/ny/junoon?date=2027-01-20">Book</a>'
        self.assertEqual(still_linked(link, [(SITE, page)]), SITE)
        self.assertIsNone(still_linked(link, [(SITE, "resy.com/cities/ny/junoon-bar")]))

    def test_what_happens_to_stored_links(self):
        today, old, new = date(2027, 1, 6), {"service": "Resy", "url": "a"}, {"service": "OpenTable", "url": "b"}
        self.assertEqual(settle(old, SITE, False, None, "", today)[1], "confirmed")
        self.assertEqual(settle(old, None, False, None, "error: timeout", today), (old, "site unreadable"))
        self.assertEqual(settle(old, None, False, new, "found on site", today)[0]["was"], "a")
        first, status = settle(old, None, False, None, "none", today)
        self.assertEqual((first["missingSince"], status), ("2027-01-06", "missing"))
        self.assertEqual(settle(first, None, False, None, "none", date(2027, 2, 1)), (None, "removed"))
        self.assertEqual(settle(old, None, True, None, "none", today), (None, "dead"))


if __name__ == "__main__":
    unittest.main()
