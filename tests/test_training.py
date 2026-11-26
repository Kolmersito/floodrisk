import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from api.app import training
from api.app.main import app
from ml.src.features import build_dataset
from ml.src.prepare_data import clean, read_zip, restrict_geography, load_geo_policy


def synthetic_dataset_zip(path: Path, counties=120, seed=0):
    """ZIP con la misma estructura que el original; datos aleatorios con señal."""
    rng = np.random.default_rng(seed)
    allowed = sorted(load_geo_policy()["allowed_fips"])[:counties]
    rows, claims, fema = [], [], []
    for i, fips in enumerate(allowed):
        risk = rng.uniform(.1, .9)
        for year in range(2000, 2027):
            if rng.random() < .1 and year not in (2025,):
                continue  # años sin registro: deben quedar como faltantes, no como cero
            total = int(rng.poisson(10))
            flood = int(min(total, rng.binomial(4, risk)))
            rows.append(dict(county_fips=fips, year=year, storm_state='X', storm_event_count=total,
                             flood_related_event_count=flood, storm_property_damage_usd=1000.0,
                             storm_crop_damage_usd=0.0, storm_total_damage_usd=float(rng.integers(0, 10**6)),
                             storm_injuries=0, storm_deaths=0, event_type_count=2))
            if rng.random() < .5:
                claims.append(dict(county_fips=fips, year=year, nfip_claim_count=int(rng.poisson(3 * risk)),
                                   nfip_paid_loss_usd=float(rng.normal(5000, 8000)), high_severity_claim_count=0))
            if rng.random() < .1:
                fema.append(dict(county_fips=fips, year=year, fema_declaration_count=1))
    rows.append(dict(rows[0], county_fips='72001'))  # territorio: se excluye
    with zipfile.ZipFile(path, 'w') as z:
        root = 'Riesgo de inundaciones para seguros en USA/'
        z.writestr(root + 'storm_events_county_year.csv', pd.DataFrame(rows).to_csv(index=False))
        z.writestr(root + 'nfip_claims_county_year.csv', pd.DataFrame(claims).to_csv(index=False))
        z.writestr(root + 'fema_declarations_county_year.csv', pd.DataFrame(fema).to_csv(index=False))
        z.writestr(root + 'data_dictionary.csv', 'column,description\nflood_related_event_count,x\n')
        z.writestr(root + 'source_manifest.json', json.dumps({'generated_at_utc': '2026-08-21T17:33:19Z'}))
    return path


class PipelineTests(unittest.TestCase):
    def test_no_invented_zeros_and_no_leakage(self):
        with tempfile.TemporaryDirectory() as d:
            path = synthetic_dataset_zip(Path(d) / 'ds.zip', counties=30)
            original = path.read_bytes()
            raw = read_zip(path)
            data = restrict_geography(clean(raw, 2025), load_geo_policy(), 2025)
            self.assertEqual(path.read_bytes(), original)  # el ZIP no se modifica
            self.assertFalse(data.storms.county_fips.str.startswith('72').any())
            self.assertTrue(data.history.nfip_claim_count.isna().any())  # ausencias = NaN, no 0
            self.assertTrue((data.claims.nfip_paid_loss_usd.dropna() >= 0).all())
            dataset, cols, _ = build_dataset(data.storms, data.history, 2005, 2025, 2)
            self.assertTrue((dataset.base_year == dataset.target_year - 2).all())
            self.assertNotIn('y', cols)
            self.assertLessEqual(dataset.base_year.max(), 2023)


class TrainingApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        base = Path(self.directory.name)
        self.patches = [patch.dict(os.environ, {'FLOODRISK_DB': str(base / 'test.db')}),
                        patch.object(training, 'TRAINING_DIR', base / 'training')]
        for p in self.patches:
            p.start()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        for p in self.patches:
            p.stop()
        self.directory.cleanup()

    def wait(self, job_id):
        for _ in range(300):
            state = self.client.get(f'/api/training/{job_id}').json()
            if state['status'] in ('terminado', 'error'):
                return state
            time.sleep(.2)
        self.fail('El entrenamiento no terminó')

    def test_full_flow_from_dataset_zip(self):
        path = synthetic_dataset_zip(Path(self.directory.name) / 'ds.zip')
        response = self.client.post('/api/training?filename=ds.zip', content=path.read_bytes(),
                                    headers={'Content-Type': 'application/zip'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['kind'], 'dataset')
        state = self.wait(response.json()['id'])
        self.assertEqual(state['status'], 'terminado', state.get('error'))
        self.assertTrue(all(s['state'] == 'hecho' for s in state['steps']))
        results = self.client.get(f"/api/training/{state['id']}/results").json()
        for name in ('referencia_constante', 'logistica', 'arboles_potenciados'):
            test = results['test'][name]
            self.assertIn('roc', test['curves'])
            self.assertEqual(sum(test['confusion'][k] for k in ('tn', 'fp', 'fn', 'tp')), test['metrics']['n'])
        activated = self.client.post(f"/api/training/{state['id']}/activate").json()
        self.assertEqual(activated['active_version'], results['model_version'])
        health = self.client.get('/health').json()
        self.assertEqual(health['active_versions'][0]['model_version'], results['model_version'])
        self.assertGreater(activated['history'], 0)

    def test_rejects_broken_or_unknown_zip(self):
        r = self.client.post('/api/training', content=b'PK\x03\x04 truncado', headers={'Content-Type': 'application/zip'})
        self.assertEqual(r.status_code, 400)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('otra_cosa.csv', 'a,b\n1,2\n')
        r = self.client.post('/api/training', content=buffer.getvalue(), headers={'Content-Type': 'application/zip'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get('/api/training').json(), [])
