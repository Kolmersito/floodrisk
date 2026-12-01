"""Relleno de condados sin modelo: reubicación AK/CT y referencia histórica NOAA."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.app import gap_fill as gf
from api.app.database import connect
from api.app.main import app
from api.app.routes import geography

SQUARE_A = {"type": "Polygon", "coordinates": [[[-150, 60], [-149, 60], [-149, 61], [-150, 61], [-150, 60]]]}
SQUARE_B = {"type": "Polygon", "coordinates": [[[-149, 60], [-148, 60], [-148, 61], [-149, 61], [-149, 60]]]}
FEATURES = [
    {"type": "Feature", "id": "02020", "properties": {"county_fips": "02020", "name": "Anchorage", "state_code": "AK"},
     "geometry": SQUARE_A},
    {"type": "Feature", "id": "02170", "properties": {"county_fips": "02170", "name": "Mat-Su", "state_code": "AK"},
     "geometry": SQUARE_B},
]


class AssignmentTests(unittest.TestCase):
    def setUp(self):
        self.locator = gf.CountyLocator(FEATURES)
        self.crosswalk = {"02": {"MATANUSKA VALLEY": ["02170"], "BRISTOL BAY": ["02170", "02020"]}}
        self.valid = {"02020", "02170"}

    def test_coordinates_win_over_zone_number(self):
        # La zona NWS 020 (Glacier Bay) NO es el borough 02020: manda la coordenada.
        row = {"STATE_FIPS": "2", "CZ_TYPE": "C", "CZ_FIPS": "20", "CZ_NAME": "GLACIER BAY",
               "BEGIN_LAT": "60.5", "BEGIN_LON": "-148.5"}
        self.assertEqual(gf.assign_event(row, self.locator, self.crosswalk, self.valid), (["02170"], "coordenadas"))

    def test_point_just_outside_snaps_to_nearest(self):
        row = {"STATE_FIPS": "2", "CZ_NAME": "X", "BEGIN_LAT": "61.05", "BEGIN_LON": "-149.95"}
        self.assertEqual(gf.assign_event(row, self.locator, self.crosswalk, self.valid)[1], "coordenadas_cercano")

    def test_without_coordinates_uses_crosswalk_or_nothing(self):
        row = {"STATE_FIPS": "2", "CZ_NAME": "Bristol Bay", "BEGIN_LAT": "", "BEGIN_LON": ""}
        self.assertEqual(gf.assign_event(row, self.locator, self.crosswalk, self.valid),
                         (["02170", "02020"], "cruce_por_nombre"))
        row["CZ_NAME"] = "ZONA DESCONOCIDA"
        self.assertEqual(gf.assign_event(row, self.locator, self.crosswalk, self.valid), ([], "sin_asignar"))


class ReferenceTests(unittest.TestCase):
    def test_frequency_counts_missing_years_as_no_event_and_smooths(self):
        k, n, p = gf.historical_frequency({2005: 3, 2006: 0, 2008: 1}, 2005, 2009)
        self.assertEqual((k, n), (2, 5))
        self.assertAlmostEqual(p, 3 / 7)
        self.assertGreater(gf.historical_frequency({}, 2005, 2025)[2], 0)  # nunca 0 % exacto

    def test_auc_and_brier(self):
        self.assertEqual(gf.auc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]), 1.0)
        self.assertEqual(gf.auc([0.5, 0.5], [0, 1]), 0.5)
        self.assertIsNone(gf.auc([0.1, 0.2], [1, 1]))
        self.assertAlmostEqual(gf.brier([1.0, 0.0], [1, 1]), 0.5)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"FLOODRISK_DB": str(Path(self.temp.name) / "test.db")})
        self.env.start()
        self.warm = patch("api.app.routes.geography.warm_up")
        self.warm.start()
        geography.clear_caches()
        self.client = TestClient(app)
        self.client.__enter__()
        payload = gf.reference_payload("02020", 2027, 2, 7, 21, 8 / 23, 2005, 2025, "oficial-x-geo2025",
                                       "2026-12-01T00:00:00Z")
        model = {"county_fips": "02170", "target_year": 2027, "probability": 0.6, "data_cutoff": "2025-12-31",
                 "generated_at": "2026-11-20T00:00:00Z", "model_version": "m1", "is_demo": False, "factors": []}
        with connect() as connection:
            connection.executemany("INSERT INTO counties VALUES (?,?,?,?)",
                                   [("02020", "Anchorage", "Alaska", "AK"), ("02170", "Mat-Su", "Alaska", "AK")])
            connection.execute("INSERT INTO active_versions VALUES (2027,'m1')")
            connection.execute("INSERT INTO predictions VALUES ('02170',2027,'m1',?)", (json.dumps(model),))
            connection.execute("INSERT INTO historical_reference VALUES ('02020',2027,?,?)",
                               (gf.REFERENCE_VERSION, json.dumps(payload)))

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.warm.stop()
        self.env.stop()
        geography.clear_caches()
        self.temp.cleanup()

    def test_prediction_falls_back_to_reference_and_says_so(self):
        body = self.client.get("/api/predictions/02020?target_year=2027").json()
        self.assertEqual(body["estimate_type"], "referencia_historica")
        self.assertEqual(body["reference"]["years_with_event"], 7)
        model = self.client.get("/api/predictions/02170?target_year=2027").json()
        self.assertEqual(model["estimate_type"], "modelo")
        self.assertEqual(self.client.get("/api/predictions/02999?target_year=2027").status_code, 404)

    def test_map_marks_reference_counties(self):
        data = {"type": "FeatureCollection", "features": FEATURES}
        with patch("api.app.routes.geography.load_geography", return_value=data):
            body = self.client.get("/api/map/AK?target_year=2027").json()
        types = {f["id"]: f["properties"]["estimate_type"] for f in body["features"]}
        self.assertEqual(types, {"02020": "referencia_historica", "02170": "modelo"})
        self.assertEqual((body["metadata"]["n_with_prediction"], body["metadata"]["n_with_reference"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
