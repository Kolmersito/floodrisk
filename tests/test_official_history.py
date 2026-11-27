import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.app import official_history as oh
from api.app.main import app

HEADER = "EVENT_ID,STATE_FIPS,CZ_TYPE,CZ_FIPS,EVENT_TYPE,BEGIN_YEARMONTH,BEGIN_DAY,YEAR\n"


def noaa_csv(rows):
    return HEADER + "".join(",".join(map(str, r)) + "\n" for r in rows)


class OfficialHistoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.directory.name, "test.db")
        self.environment = patch.dict(os.environ, {"FLOODRISK_DB": self.db})
        self.environment.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.environment.stop()
        self.directory.cleanup()

    def test_fips_only_for_county_events(self):
        self.assertEqual(oh.county_fips_from_noaa({"CZ_TYPE": "C", "STATE_FIPS": "48", "CZ_FIPS": "201"}), "48201")
        self.assertEqual(oh.county_fips_from_noaa({"CZ_TYPE": "C", "STATE_FIPS": "6", "CZ_FIPS": "37"}), "06037")
        self.assertIsNone(oh.county_fips_from_noaa({"CZ_TYPE": "Z", "STATE_FIPS": "48", "CZ_FIPS": "213"}))

    def test_aggregate_counts_and_no_invented_zero(self):
        text = noaa_csv([
            (1, 48, "C", 201, "Flash Flood", 201708, 27, 2017),
            (1, 48, "C", 201, "Flash Flood", 201708, 27, 2017),  # duplicado
            (2, 48, "C", 201, "Heavy Rain", 201708, 28, 2017),
            (3, 48, "C", 201, "Hail", 201705, 2, 2017),
            (4, 48, "Z", 213, "Storm Surge/Tide", 201708, 26, 2017),
            (5, 48, "C", 453, "Hail", 201703, 1, 2017),
        ])
        data = oh.aggregate_noaa_all_definitions(text, 2017)
        self.assertEqual(data["totals"], {"48201": 3, "48453": 1})
        self.assertEqual(data["by_def"]["base"]["48201"], 1)
        self.assertEqual(data["by_def"]["lluvia"]["48201"], 2)
        self.assertEqual(data["data_through"], "2017-08-28")
        rows = oh.build_rows({2017: data}, "lluvia", None, None, 2026, 2005, 2026)
        by_key = {(r["county_fips"], r["year"]): r for r in rows}
        self.assertEqual(by_key[("48453", 2017)]["noaa_event_count"], 0)  # tuvo eventos NOAA, ninguno de inundación
        self.assertNotIn(("48001", 2017), by_key)  # sin registro: sin fila

    def test_calibration_picks_matching_definition(self):
        text = noaa_csv([(1, 48, "C", 201, "Flash Flood", 201708, 27, 2017),
                         (2, 48, "C", 201, "Heavy Rain", 201708, 28, 2017)])
        data = {2017: oh.aggregate_noaa_all_definitions(text, 2017)}
        calibration = oh.calibrate(data, {("48201", 2017): 2})
        self.assertEqual(oh.choose_definition(calibration), "lluvia")

    def test_fema_aggregation(self):
        records = [
            {"disasterNumber": 4332, "fipsStateCode": "48", "fipsCountyCode": "201", "incidentBeginDate": "2017-08-23T00:00:00.000Z"},
            {"disasterNumber": 4332, "fipsStateCode": "48", "fipsCountyCode": "201", "incidentBeginDate": "2017-08-23T00:00:00.000Z"},
            {"disasterNumber": 9999, "fipsStateCode": "48", "fipsCountyCode": "000", "incidentBeginDate": "2017-01-01"},
        ]
        self.assertEqual(oh.aggregate_fema_declarations(records), {("48201", 2017): 1})
        claims = oh.aggregate_nfip([{"countyCode": "48201", "yearOfLoss": 2017, "amountPaidOnBuildingClaim": 100,
                                     "amountPaidOnContentsClaim": 50}])
        self.assertEqual(claims, {("48201", 2017): (1, 150.0)})

    def test_complete_endpoint_fills_gaps_and_marks_partial(self):
        connection = sqlite3.connect(self.db)
        with connection:
            connection.execute("INSERT INTO counties VALUES ('48201','Harris','TX','TX')")
            connection.executemany("INSERT INTO history VALUES ('48201',?,?,?)",
                                   [(2016, 8, 0), (2017, 23, 0), (2021, 3, 1)])
        connection.close()
        noaa = {
            2017: oh.aggregate_noaa_all_definitions(noaa_csv([(1, 48, "C", 201, "Flood", 201708, 27, 2017)]), 2017),
            2021: oh.aggregate_noaa_all_definitions(noaa_csv([(2, 48, "C", 201, "Flood", 202106, 1, 2021)]), 2021),
            2026: oh.aggregate_noaa_all_definitions(noaa_csv([(3, 48, "C", 201, "Flood", 202605, 1, 2026)]), 2026),
        }
        rows = oh.build_rows(noaa, "base", {("48201", 2017): 1}, None, 2026, 2005, 2026)
        oh.save_version(rows, {"retrieved_at": "2026-11-27T00:00:00+00:00", "hasta": 2026, "definicion": "base",
                               "fuentes": [{"nombre": "NOAA"}]})
        body = self.client.get("/api/history/48201/completo").json()
        years = {e["year"]: e for e in body["entries"]}
        self.assertEqual(min(years), 2005)
        self.assertEqual(max(years), 2026)
        self.assertIsNone(years[2005]["event_count"])  # sin registro: null, no 0
        self.assertEqual((years[2017]["event_count"], years[2017]["source"]), (23, "dataset"))
        self.assertEqual(years[2017]["fema_declarations"], 1)
        self.assertEqual((years[2021]["event_count"], years[2021]["source"]), (1, "noaa_oficial"))  # demo no se usa
        self.assertTrue(years[2026]["is_partial"])
        self.assertFalse(years[2017]["is_partial"])
        # La tabla de entrenamiento y las predicciones no cambian.
        connection = sqlite3.connect(self.db)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM history").fetchone()[0], 3)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM predictions").fetchone()[0], 0)
        connection.close()


if __name__ == "__main__":
    unittest.main()
