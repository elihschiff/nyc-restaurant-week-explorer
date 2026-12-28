import unittest

from scripts.enrich_health_inspections import (
    is_confident,
    match_restaurants,
    name_similarity,
    normalize_address,
    normalize_name,
    same_building,
)


class HealthMatchingTest(unittest.TestCase):
    def test_location_suffixes_do_not_hide_a_brand_match(self) -> None:
        self.assertEqual(normalize_name("Gyu-Kaku - Times Square"), "gyu kaku")
        self.assertEqual(normalize_name("Anassa Taverna - Manhattan"), "anassa taverna")

    def test_address_abbreviations_are_normalized(self) -> None:
        self.assertEqual(
            normalize_address("145 East 39th Street"),
            normalize_address("145 E. 39 ST"),
        )

    def test_nearby_matching_name_is_confident(self) -> None:
        self.assertTrue(
            is_confident(
                {
                    "name": 0.91,
                    "address": 0.70,
                    "distanceMiles": 0.04,
                    "sameZip": True,
                    "phone": False,
                }
            )
        )

    def test_shared_address_does_not_match_an_unrelated_business(self) -> None:
        self.assertFalse(
            is_confident(
                {
                    "name": 0.27,
                    "address": 1.0,
                    "distanceMiles": 0.01,
                    "sameZip": True,
                    "phone": False,
                }
            )
        )

    def test_shared_phone_needs_location_or_name_evidence(self) -> None:
        self.assertFalse(
            is_confident(
                {
                    "name": 0.30,
                    "address": 0.35,
                    "distanceMiles": 1.4,
                    "sameZip": False,
                    "phone": True,
                }
            )
        )

    def test_spelled_out_avenues_match_numbered_ones(self) -> None:
        self.assertEqual(normalize_address("630 Ninth Ave."), normalize_address("630 9 AVENUE"))
        self.assertTrue(same_building("630 9 ave", "630 9 ave"))
        self.assertFalse(same_building("630 9 ave", "632 9 ave"))
        self.assertFalse(same_building("630 9 ave", "630 10 ave"))

    def test_shared_permit_matches_one_of_its_rooms(self) -> None:
        name = "CARVERSTEAK (1FL)/ROSEVALE(2FL)/ STARCHILD (27FL)"
        health = {"EntityName": name, "_normalizedName": normalize_name(name)}
        self.assertGreater(name_similarity("rosevale cocktail room", health), 0.9)
        self.assertLess(name_similarity("sushi lab rooftop", health), 0.6)

    def test_reissued_permit_keeps_the_graded_record(self) -> None:
        def permit(camis: str, grade: str) -> dict:
            return {
                "EntityName": "COSME",
                "CurrentDecalNumber": camis,
                "Grade": grade,
                "MostRecentVendingBoro": "Manhattan",
                "MostRecentVendingLocation": "35 EAST   21 STREET",
                "MostRecentZipCode": "10010",
                "MostRecent_Latitude": 40.7396,
                "MostRecent_Longitude": -73.9884,
            }

        restaurant = {
            "name": "Cosme",
            "slug": "cosme",
            "borough": "Manhattan",
            "address": {"street": "35 E. 21st St.", "postal_code": "10010"},
            "coordinates": {"lat": 40.7396, "lon": -73.9884},
        }
        rows = [permit("50014517", "A"), permit("50191319", "Not Yet Graded")]
        matches, _ = match_restaurants([restaurant], rows, {})
        self.assertEqual(matches["cosme"][0]["CurrentDecalNumber"], "50014517")


if __name__ == "__main__":
    unittest.main()
