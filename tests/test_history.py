import json
import tempfile
import unittest
from pathlib import Path

from scripts.build_history import (
    Registry,
    Vocabulary,
    add_snapshot,
    assign_season,
    clean_text,
    file_name_matches,
    load_history,
    menu_conflicts,
    merge_captures,
    normalize_name,
    parse_offer,
    parse_offers,
    printed_twice,
    season_from_capture,
    season_from_dates,
    season_named_in_menu,
    write,
)

BUCKET = "https://nyc-tourism-public.s3.amazonaws.com/"


def record(slug, name, **extra):
    return {"slug": slug, "name": name, "crmId": None, **extra}


class PriceParsingTest(unittest.TestCase):
    def test_listing_notation(self) -> None:
        self.assertEqual(parse_offer("$45 Lunch Price"), ("lunch", 45))
        self.assertEqual(parse_offer("$45 Sunday Lunch/Brunch Price"), ("sunday_lunch_brunch", 45))
        self.assertEqual(parse_offer("$60 Sunday Dinner Price"), ("sunday_dinner", 60))

    def test_page_notation_with_and_without_the_word_price(self) -> None:
        self.assertEqual(parse_offer("Dinner_Price_60"), ("dinner", 60))
        self.assertEqual(parse_offer("Sunday_LunchBrunch_Price_30"), ("sunday_lunch_brunch", 30))
        self.assertEqual(parse_offer("Sunday_Dinner_45"), ("sunday_dinner", 45))

    def test_unknown_offers_are_never_guessed(self) -> None:
        for value in ("Dinner", "Not Offering Lunch", "Happy_Hour_Price_30", "$ Dinner Price", "", None):
            self.assertIsNone(parse_offer(value))
        self.assertIsNone(parse_offers([]))
        self.assertIsNone(parse_offers(["Signature Dining"]))

    def test_same_shape_as_the_current_data(self) -> None:
        self.assertEqual(
            parse_offers(["Dinner_Price_60", "Lunch_Price_45", "Dinner_Price_45", "Dinner_Price_45"]),
            {"lunch": [45], "dinner": [45, 60]})


class SeasonAssignmentTest(unittest.TestCase):
    def test_page_dates_decide(self) -> None:
        self.assertEqual(season_from_dates("Week 1 (Jan 20-Jan 25)", 2026), "winter-2026")
        self.assertEqual(season_from_dates("Week 1 (Jan 16-21)", 2024), "winter-2024")
        self.assertEqual(season_from_dates("From July 21 to August 17, explore", 2025), "summer-2025")
        self.assertEqual(season_from_dates("from January 21, 2025, through February 9, 2025.", 2025), "winter-2025")

    def test_other_promotions_do_not_count(self) -> None:
        self.assertIsNone(season_from_dates("hotel bookings from Jan 2–Feb 9", 2025))
        self.assertIsNone(season_from_dates("2-for-1 tickets from February 17–March 9", 2025))
        self.assertIsNone(season_from_dates("From July 21 to August 17", 2024))

    def test_a_dated_page_beats_its_capture_date(self) -> None:
        self.assertEqual(
            assign_season("20250912000000", "From July 21 to August 17", None), ("summer-2025", "dates"))

    def test_an_undated_page_needs_a_capture_during_the_season(self) -> None:
        self.assertEqual(assign_season("20240130000000", "", BUCKET + "menus-1-A-menu.pdf")[0], "winter-2024")
        self.assertIsNone(assign_season("20240430000000", "", None)[0])

    def test_an_undated_page_with_another_seasons_menu_is_not_assigned(self) -> None:
        self.assertIsNone(assign_season("20250201000000", "", BUCKET + "srw24/menus/1-A-menu.pdf")[0])

    def test_capture_window(self) -> None:
        self.assertEqual(season_from_capture("20260110133306"), "winter-2026")
        self.assertIsNone(season_from_capture("20260401000000"))

    def test_menu_naming_its_season(self) -> None:
        self.assertEqual(season_named_in_menu("NYC Restaurant Week® Winter 2026 LUNCH $30"), "winter-2026")
        self.assertEqual(season_named_in_menu("Summer Restaurant Week Dinner 2023"), "summer-2023")
        self.assertEqual(season_named_in_menu("JULY 22-AUGUST 18"), "summer-2024")
        self.assertIsNone(season_named_in_menu("Dinner $45"))

    def test_menu_of_another_season_conflicts(self) -> None:
        self.assertTrue(menu_conflicts("Restaurant Week Summer 2025", "winter-2026"))
        self.assertTrue(menu_conflicts("Restaurant Week 2024", "winter-2026"))
        self.assertFalse(menu_conflicts("Restaurant Week 2025", "winter-2026"))
        self.assertFalse(menu_conflicts("Dinner $60", "winter-2026"))
        self.assertFalse(menu_conflicts("Restaurant Week\nSancerre Blanc 2022", "winter-2026"))


class MatchingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = Registry()
        self.registry.add(record("carmines-uws", "Carmine's", borough="Manhattan", neighborhood="Upper West Side",
                                 coordinates={"lat": 40.7911, "lon": -73.9740}))

    def test_exact_slug(self) -> None:
        self.assertEqual(self.registry.match(record("carmines-uws", "Carmines NYC")), "carmines-uws")

    def test_same_name_and_place_under_an_old_slug(self) -> None:
        self.assertEqual(
            self.registry.match(record("carmines", "Carmine’s", borough="Manhattan", neighborhood="Upper West Side")),
            "carmines-uws")

    def test_another_branch_stays_separate(self) -> None:
        for place in (
            {"borough": "Manhattan", "neighborhood": "Times Square"},
            {"borough": "Manhattan", "neighborhood": None},
            {"coordinates": {"lat": 40.7575, "lon": -73.9866}},
            {},
        ):
            self.assertIsNone(self.registry.match(record("carmines-ts", "Carmine's", **place)))

    def test_similar_names_are_not_joined(self) -> None:
        self.assertIsNone(self.registry.match(
            record("carmines-bar", "Carmine's Bar", borough="Manhattan", neighborhood="Upper West Side")))

    def test_ambiguous_names_are_not_joined(self) -> None:
        # Two branches 330 m apart, and an older record halfway between them.
        self.registry.add(record("carmines-2", "Carmine's", coordinates={"lat": 40.7941, "lon": -73.9740}))
        self.assertEqual(list(self.registry.records), ["carmines-uws", "carmines-2"])
        self.assertIsNone(self.registry.match(
            record("carmines-old", "Carmine's", coordinates={"lat": 40.7926, "lon": -73.9740})))

    def test_names(self) -> None:
        self.assertEqual(normalize_name("The Café & Bar"), "cafe and bar")

    def test_menu_file_name_needs_the_whole_restaurant_name(self) -> None:
        url = BUCKET + "srw25/menus/45461-Ootoya-Chelsea-menu.pdf"
        self.assertTrue(file_name_matches(url, "Ootoya - Chelsea"))
        self.assertFalse(file_name_matches(url, "Ootoya - Times Square"))
        self.assertFalse(file_name_matches(url, "Ootoya"))
        self.assertTrue(file_name_matches(BUCKET + "menus-41676-Richmond-menu.pdf", "The Richmond"))


class CaptureMergeTest(unittest.TestCase):
    def test_latest_capture_with_prices_wins(self) -> None:
        base = {"season": "winter-2026", "menuUrl": None}
        merged = merge_captures([
            {**base, "timestamp": "20260110000000", "mealPrices": {"lunch": [30]}},
            {**base, "timestamp": "20260205000000", "mealPrices": {"lunch": [45]}, "menuUrl": "a"},
            {**base, "timestamp": "20260206000000", "mealPrices": None},
            {**base, "timestamp": "20260301000000", "mealPrices": {"lunch": [60]}},
        ])
        self.assertEqual(merged["mealPrices"], {"lunch": [45]})
        self.assertEqual(merged["menuUrls"], ["a"])


class MenuTextTest(unittest.TestCase):
    GOOD = "Roasted chicken with garlic potatoes and green salad then chocolate cake with vanilla cream " * 6

    def test_garbage_is_dropped(self) -> None:
        vocabulary = Vocabulary([self.GOOD] * 3)
        self.assertEqual(vocabulary.choose(self.GOOD, ""), clean_text(self.GOOD))
        self.assertIsNone(vocabulary.choose("xqzv kjwq pzzt " * 20, ""))
        self.assertIsNone(vocabulary.choose("$45", ""))
        self.assertEqual(vocabulary.choose("R o a s t e d c h i c k e n " * 9, self.GOOD), clean_text(self.GOOD))


    def test_lines_drawn_twice_are_not_clean(self) -> None:
        self.assertTrue(printed_twice("heirloom tomato soupheirloom tomato soup\n" * 6 + "roasted chicken\n" * 4))
        self.assertFalse(printed_twice("oysters ............... 26\n" * 6))


class SnapshotTest(unittest.TestCase):
    def snapshot(self, slug="a", price=60):
        return {
            "event": {"official_program_start": "2027-01-19", "official_program_end": "2027-02-11"},
            "restaurants": [{
                "slug": slug, "name": "A", "borough": "Manhattan", "neighborhood": "SoHo",
                "mealPrices": {"dinner": [price]}, "weeksParticipating": ["Week 1", "Week 2"],
                "menu": {"url": "u", "text": "Soup"}, "officialDetailUrl": "d"}]}

    def history(self):
        old = {"mealPrices": {"dinner": [45]}, "weeks": 4, "menuUrl": None, "menuText": None, "sourceUrl": "s"}
        return {
            "generatedAt": "", "restaurants": {
                "a": {"name": "A", "seasons": {"summer-2026": old}}, "gone": {"name": "Gone", "seasons": {"summer-2026": old}}},
            "seasons": [{"id": "summer-2026", "label": "Summer 2026", "start": "2026-07-20", "end": "2026-08-16",
                         "listing": "complete", "restaurants": 2, "withMenus": 0, "source": ""}]}

    def test_a_new_season_is_added_and_can_be_replaced(self) -> None:
        history = add_snapshot(self.history(), self.snapshot(), "winter-2027")
        history = add_snapshot(history, self.snapshot(price=30), "winter-2027", with_menus=True)
        self.assertEqual([s["id"] for s in history["seasons"]], ["summer-2026", "winter-2027"])
        self.assertEqual(history["seasons"][1]["restaurants"], 1)
        self.assertEqual(history["seasons"][1]["label"], "Winter 2027")
        self.assertEqual(history["restaurants"]["a"]["seasons"]["winter-2027"], {
            "mealPrices": {"dinner": [30]}, "weeks": 2, "menuUrl": "u", "menuText": "Soup", "sourceUrl": "d"})
        self.assertIn("gone", history["restaurants"])

    def test_a_changed_slug_is_joined_only_where_the_location_is_known(self) -> None:
        apart = add_snapshot(self.history(), self.snapshot("a-soho"), "winter-2027")
        self.assertEqual(sorted(apart["restaurants"]), ["a", "a-soho", "gone"])
        places = {"restaurants": [{"slug": "a", "borough": "Manhattan", "neighborhood": "SoHo"}]}
        joined = add_snapshot(self.history(), self.snapshot("a-soho"), "winter-2027", places=places)
        self.assertEqual(sorted(joined["restaurants"]), ["a-soho", "gone"])
        self.assertEqual(list(joined["restaurants"]["a-soho"]["seasons"]), ["summer-2026", "winter-2027"])

    def test_large_menu_texts_move_to_their_own_file_and_back(self) -> None:
        history = add_snapshot(self.history(), self.snapshot(), "winter-2027", with_menus=True)
        history["restaurants"]["a"]["seasons"]["winter-2027"]["menuText"] = "x" * 4_100_000
        with tempfile.TemporaryDirectory() as folder:
            output, menus = Path(folder, "history.json"), Path(folder, "history-menus.json")
            write(history, output, menus)
            self.assertLess(output.stat().st_size, 5_000)
            self.assertEqual(list(json.loads(menus.read_text())), ["a"])
            self.assertEqual(load_history(output, menus), history)


if __name__ == "__main__":
    unittest.main()
