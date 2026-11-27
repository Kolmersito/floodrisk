import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.app import official_events as oe
from api.app import official_history as oh
from api.app.main import app

HEADER = ("EVENT_ID,EPISODE_ID,STATE_FIPS,CZ_TYPE,CZ_FIPS,CZ_NAME,EVENT_TYPE,BEGIN_DATE_TIME,END_DATE_TIME,"
          "DAMAGE_PROPERTY,DAMAGE_CROPS,DEATHS_DIRECT,DEATHS_INDIRECT,INJURIES_DIRECT,INJURIES_INDIRECT,"
          "FLOOD_CAUSE,BEGIN_LOCATION,EPISODE_NARRATIVE,EVENT_NARRATIVE,BEGIN_YEARMONTH,BEGIN_DAY,YEAR\n")


def noaa_csv(rows):
    return HEADER + "".join(",".join(f'"{v}"' for v in r) + "\n" for r in rows)


HARVEY = (1, 10, 48, "C", 201, "HARRIS", "Flash Flood", "26-AUG-17 21:45:00", "27-AUG-17 01:00:00", "10.00B", "", 36, 2,
          0, 0, "Heavy Rain / Tropical System", "HOUSTON",
          "Harvey made landfall as a category 4 hurricane near Rockport.", "Catastrophic flooding.", 201708, 26, 2017)
OLD_REF = (2, 11, 48, "C", 201, "HARRIS", "Flash Flood", "18-APR-09 11:02:00", "18-APR-09 15:00:00", "1.5M", "", 0, 0,
           0, 0, "Heavy Rain", "", "Storms over Galveston.", "Exceeds the rate measured during Tropical Storm Allison.",
           200904, 18, 2009)
HAIL = (3, 12, 48, "C", 201, "HARRIS", "Hail", "01-MAR-17 10:00:00", "01-MAR-17 10:05:00", "", "", 0, 0, 0, 0, "", "",
        "", "", 201703, 1, 2017)


class HistoryDetailTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.directory.name, "main.db")
        self.detail = os.path.join(self.directory.name, "detalle.db")
        self.environment = patch.dict(os.environ, {"FLOODRISK_DB": self.db, "FLOODRISK_DETAIL_DB": self.detail})
        self.environment.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.environment.stop()
        self.directory.cleanup()

    def test_parsers(self):
        self.assertEqual(oe.parse_damage("10.00B"), 1e10)
        self.assertEqual(oe.parse_damage("500.00K"), 5e5)
        self.assertIsNone(oe.parse_damage(""))
        self.assertEqual(oe.parse_noaa_datetime("26-AUG-17 21:45:00"), "2017-08-26T21:45")

    def test_named_storm_is_conservative(self):
        harvey = oe.extract_noaa_details(noaa_csv([HARVEY, HAIL]), 2017, oh.LLUVIA)["48201"]
        self.assertEqual(harvey["eventos"][0]["named_storm"], "Hurricane Harvey")
        self.assertEqual(harvey["eventos"][0]["deaths"], 38)
        self.assertEqual(harvey["otros"], {"Hail": 1})
        old = oe.extract_noaa_details(noaa_csv([OLD_REF]), 2009, oh.LLUVIA)["48201"]
        self.assertIsNone(old["eventos"][0]["named_storm"])  # Allison 2001 solo se menciona

    def test_year_endpoint_and_zero_fill(self):
        connection = sqlite3.connect(self.db)
        with connection:
            connection.executemany("INSERT INTO counties VALUES (?,?,?,?)",
                                   [("48201", "Harris", "Texas", "TX"), ("08003", "Alamosa County", "Colorado", "CO")])
            connection.execute("INSERT INTO history VALUES ('48201',2017,1,0)")
        connection.close()
        noaa = {2017: oh.aggregate_noaa_all_definitions(noaa_csv([HARVEY, HAIL]), 2017)}
        rows = oh.build_rows(noaa, "lluvia", None, None, 2026, 2005, 2026)
        oh.save_version(rows, {"retrieved_at": "2026-11-27T00:00:00+00:00", "hasta": 2017, "definicion": "lluvia",
                               "anios_noaa": [2017], "fuentes": [{"nombre": "NOAA"}]})
        detail = oe.connect_detail(self.detail, create=True)
        by_county = oe.extract_noaa_details(noaa_csv([HARVEY, HAIL]), 2017, oh.LLUVIA)
        oe.save_noaa(detail, {f: {2017: d} for f, d in by_county.items()}, {2017: 1})
        oe.save_fema_declarations(detail, oe.fema_declaration_rows([{
            "disasterNumber": 4332, "fipsStateCode": "48", "fipsCountyCode": "201", "declarationType": "DR",
            "declarationTitle": "HURRICANE HARVEY", "incidentType": "Hurricane", "declarationDate": "2017-08-25T00:00:00.000Z",
            "incidentBeginDate": "2017-08-23T00:00:00.000Z", "paProgramDeclared": True}]))
        oe.set_meta(detail, source_version="x", fema_consultado="2026-11-27")
        detail.close()

        body = self.client.get("/api/history/48201/anio/2017").json()
        self.assertEqual(body["resumen"]["eventos_inundacion"], 1)
        self.assertEqual(body["resumen"]["muertes"], 38)
        self.assertEqual(body["resumen"]["tormentas_con_nombre"], ["Hurricane Harvey"])
        self.assertEqual(body["fema"][0]["title"], "HURRICANE HARVEY")
        self.assertEqual(body["otros_eventos"], {"Hail": 1})

        # Condado sin ningún registro NOAA en un año consultado: 0 real, no s/d; y detalle vacío claro.
        years = {e["year"]: e for e in self.client.get("/api/history/08003/completo").json()["entries"]}
        self.assertEqual((years[2017]["event_count"], years[2017]["sin_eventos_noaa"]), (0, True))
        self.assertIsNone(years[2005]["event_count"])  # año sin archivo NOAA consultado: sigue s/d
        empty = self.client.get("/api/history/08003/anio/2017").json()
        self.assertEqual((empty["resumen"]["eventos_inundacion"], empty["fema"], empty["otros_eventos"]), (0, [], {}))
        self.assertTrue(empty["disponible"]["detalle_noaa"])

        # El historial del modelo no cambia.
        connection = sqlite3.connect(self.db)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM history").fetchone()[0], 1)
        connection.close()


if __name__ == "__main__":
    unittest.main()
