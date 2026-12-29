import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import build_health_archive as health  # noqa: E402

MICE = "Evidence of mice or live mice in establishment's food or non-food areas."
CITED = "Violations were cited in the following area(s)."
CYCLE = "Cycle Inspection / Initial Inspection"


def row(**changes):
    base = {
        "camis": "100",
        "dba": "TEST  CAFE",
        "boro": "Manhattan",
        "building": "1",
        "street": "MAIN   STREET",
        "zipcode": "10001",
        "phone": "2125550100",
        "cuisine_description": "American",
        "inspection_date": "2024-05-01T00:00:00.000",
        "action": CITED,
        "violation_code": "04L",
        "violation_description": MICE,
        "critical_flag": "Critical",
        "score": "12",
        "grade": "A",
        "grade_date": "2024-05-01T00:00:00.000",
        "record_date": "2026-12-25T06:00:00.000",
        "inspection_type": CYCLE,
        "latitude": "40.7",
        "longitude": "-73.9",
    }
    base.update(changes)
    return base


def merge(archive, *rows):
    return archive.merge(health.Snapshot(rows, archive.codes))


def stored(archive, camis="100"):
    return json.loads(archive.lines[camis])


class GroupingTests(unittest.TestCase):
    def setUp(self):
        self.archive = health.Archive()

    def test_rows_become_one_inspection_and_repeats_are_dropped(self):
        second = row(
            violation_code="08A",
            violation_description="Not free of harborage.",
            critical_flag="Not Critical",
        )
        merge(self.archive, row(), second, row())
        data = stored(self.archive)
        self.assertEqual(data["name"], "TEST CAFE")
        self.assertEqual(data["address"], "1 MAIN STREET")
        self.assertEqual(
            data["inspections"],
            [
                {
                    "date": "2024-05-01",
                    "type": CYCLE,
                    "result": "Violations cited",
                    "score": 12,
                    "grade": "A",
                    "gradeDate": "2024-05-01",
                    "critical": ["04L"],
                    "notCritical": ["08A"],
                }
            ],
        )

    def test_same_day_different_types_stay_separate(self):
        merge(self.archive, row(), row(inspection_type="Trans Fat / Initial Inspection", score=""))
        items = stored(self.archive)["inspections"]
        self.assertEqual(len(items), 2)
        self.assertEqual(sum("score" in item for item in items), 1)

    def test_1900_is_a_restaurant_without_inspections(self):
        merge(self.archive, row(inspection_date="01/01/1900", inspection_type="", action=""))
        self.assertEqual(stored(self.archive)["inspections"], [])

    def test_zero_score_is_not_missing(self):
        merge(self.archive, row(score="0"), row(inspection_date="2024-06-01", score=""))
        merge(self.archive, row(inspection_date="2024-07-01", score="-1"))
        placeholder, missing, zero = stored(self.archive)["inspections"]
        self.assertNotIn("score", placeholder)
        self.assertNotIn("score", missing)
        self.assertEqual(zero["score"], 0)

    def test_closures_and_unknown_actions_are_kept(self):
        closed = (
            "Establishment Closed by DOHMH.  Violations were cited in the following area(s) "
            "and those requiring immediate action were addressed."
        )
        merge(
            self.archive,
            row(action=closed),
            row(inspection_date="2024-05-03", action="Establishment re-opened by DOHMH"),
            row(inspection_date="2024-05-04", action="Something new."),
        )
        self.assertEqual(
            [item["result"] for item in stored(self.archive)["inspections"]],
            ["Something new.", "Re-opened by DOHMH", "Closed by DOHMH"],
        )

    def test_old_export_spellings(self):
        merge(
            self.archive,
            row(
                boro="BROOKLYN",
                inspection_date="05/01/2024",
                critical_flag="Y",
                grade="Not Yet Graded",
                cuisine_description="Caf\u00c3\u00a9",
                latitude="0",
            ),
        )
        data = stored(self.archive)
        self.assertEqual((data["borough"], data["cuisine"]), ("Brooklyn", "Caf\u00e9"))
        self.assertNotIn("lat", data)
        self.assertEqual(data["inspections"][0]["grade"], "N")
        self.assertEqual(data["inspections"][0]["critical"], ["04L"])

    def test_letters_of_the_2021_export(self):
        merge(
            self.archive,
            row(action="G", critical_flag="C"),
            row(action="G", critical_flag="A", violation_code="20F", violation_description="Sign."),
            row(action="O", inspection_date="2024-05-03"),
        )
        reopened, closed = stored(self.archive)["inspections"]
        self.assertEqual((reopened["result"], closed["result"]), ("Re-opened by DOHMH", "Closed by DOHMH"))
        self.assertEqual((closed["critical"], closed["notCritical"]), (["04L"], ["20F"]))

    def test_unrecognised_values_are_reported(self):
        snapshot = health.Snapshot([row(action="Q", critical_flag="?")], self.archive.codes)
        self.assertEqual(sum(snapshot.unrecognised.values()), 2)

    def test_violation_without_code_keeps_its_text(self):
        merge(self.archive, row(violation_code="", violation_description="Odd one."))
        self.assertEqual(stored(self.archive)["inspections"][0]["critical"], ["Odd one."])

    def test_new_wording_gets_its_own_reference(self):
        merge(self.archive, row(), row(inspection_date="2020-01-01", violation_description="Milk."))
        newest, oldest = stored(self.archive)["inspections"]
        texts = {self.archive.codes.text(item["critical"][0]) for item in (newest, oldest)}
        self.assertEqual(texts, {MICE, "Milk."})


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.archive = health.Archive()
        merge(self.archive, row(), row(camis="200", dba="GONE"))

    def test_dropped_records_are_kept_and_marked(self):
        later = {"record_date": "2027-01-10T00:00:00.000", "dba": "NEW NAME"}
        merge(self.archive, row(inspection_date="2027-01-05", **later))
        gone, open_ = stored(self.archive, "200"), stored(self.archive)
        self.assertEqual(gone["lastSeen"], "2026-12-25")
        self.assertEqual(len(gone["inspections"]), 1)
        self.assertNotIn("lastSeen", open_)
        self.assertEqual(open_["name"], "NEW NAME")
        self.assertNotIn("lastSeen", open_["inspections"][0])
        self.assertEqual(open_["inspections"][1]["lastSeen"], "2026-12-25")
        self.assertEqual(self.archive.source_date, "2027-01-10")

    def test_newer_score_replaces_older_whatever_the_order(self):
        old = row(record_date="01/01/2025", score="28", grade="Z", dba="OLD NAME")
        merge(self.archive, old, row(record_date="01/01/2025", inspection_date="2022-02-02"))
        forward = stored(self.archive)
        self.assertEqual(forward["name"], "TEST CAFE")
        self.assertEqual([i["score"] for i in forward["inspections"]], [12, 12])
        self.assertEqual(forward["inspections"][1]["lastSeen"], "2025-01-01")

        self.assertEqual(
            forward["inspections"][0]["revisions"],
            [
                {
                    "result": "Violations cited",
                    "score": 28,
                    "grade": "Z",
                    "gradeDate": "2024-05-01",
                    "critical": ["04L"],
                    "lastSeen": "2025-01-01",
                }
            ],
        )

        other = health.Archive()
        merge(other, old, row(record_date="01/01/2025", inspection_date="2022-02-02"))
        merge(other, row(), row(camis="200", dba="GONE"))
        self.assertEqual(other.lines, self.archive.lines)

    def test_repeat_is_byte_identical_and_survives_reload(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.archive.write(directory, "one")
            before = {p.name: p.read_bytes() for p in directory.iterdir()}
            again = health.Archive.load(directory)
            merge(again, row(camis="200", dba="GONE"), row())
            again.write(directory, "two")
            after = {p.name: p.read_bytes() for p in directory.iterdir()}
            manifests = [json.loads(files.pop("manifest.json")) for files in (before, after)]
            self.assertEqual(before, after)
            self.assertEqual([m.pop("checkedAt") for m in manifests], ["one", "two"])
            self.assertEqual(manifests[0], manifests[1])
            lines = gzip.decompress(after["manhattan.jsonl.gz"]).decode().splitlines()
            self.assertEqual([json.loads(line)["camis"] for line in lines], ["100", "200"])


class SiteTests(unittest.TestCase):
    def test_only_matched_restaurants_newest_first(self):
        archive = health.Archive()
        merge(archive, row(), row(inspection_date="2025-01-01", score=""), row(camis="200"))
        history = health.site_history(
            archive,
            [
                {"slug": "cafe", "healthInspection": {"camis": "100"}},
                {"slug": "unmatched"},
                {"slug": "unknown", "healthInspection": {"camis": "999"}},
            ],
            "now",
        )
        self.assertEqual(list(history["restaurants"]), ["cafe"])
        newest, oldest = history["restaurants"]["cafe"]["inspections"]
        self.assertEqual((newest["date"], newest["score"]), ("2025-01-01", None))
        self.assertEqual((oldest["critical"], oldest["violations"], oldest["codes"]), (1, 1, ["04L"]))
        self.assertEqual(history["codes"], {"04L": MICE})


if __name__ == "__main__":
    unittest.main()
