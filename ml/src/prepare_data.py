"""Lectura, verificación y limpieza del ZIP original de datasets.

Lógica trasladada de los cuadernos 02 y 03 (experimental-v2-geo):
- El ZIP se lee en memoria y nunca se modifica ni se extrae al disco.
- Se conservan los FIPS de cinco dígitos con ceros iniciales; se excluyen ``XX000``
  y los territorios (alcance: 50 estados y D. C.).
- Las uniones se validan uno a uno y las ausencias quedan como faltantes:
  no se inventan ceros para años sin registro.
- Las pérdidas NFIP negativas se marcan y se tratan como desconocidas.
- Política geográfica v2: solo códigos con geometría Census 2025 y cuarentena de
  pares código-año con conflicto de nombre en NOAA 2025.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import zipfile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
GEO_POLICY_PATH = ROOT / "ml/config/politica_geografica_v2.json"

MAX_MEMBER_BYTES = 100_000_000
REQUIRED_TABLES = ["storm_events_county_year.csv", "nfip_claims_county_year.csv",
                   "fema_declarations_county_year.csv", "data_dictionary.csv"]
STATE_CODES = set("01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 "
                  "31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56".split())
STORM_COLS = ["storm_event_count", "flood_related_event_count", "storm_total_damage_usd",
              "storm_injuries", "storm_deaths"]
CLAIM_COLS = ["nfip_claim_count", "nfip_paid_loss_usd", "high_severity_claim_count", "nfip_negative_adjustment"]
FEMA_COLS = ["fema_declaration_count"]
VALUE_COLS = STORM_COLS + CLAIM_COLS + FEMA_COLS


@dataclass
class RawData:
    tables: dict[str, pd.DataFrame]
    manifest: dict
    zip_sha256: str


@dataclass
class CleanData:
    storms: pd.DataFrame
    claims: pd.DataFrame
    fema: pd.DataFrame
    history: pd.DataFrame
    quality: list[dict] = field(default_factory=list)
    exclusions: pd.DataFrame | None = None


def load_geo_policy(path: Path = GEO_POLICY_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_zip(path: Path) -> RawData:
    """Lee los cuatro CSV y el manifiesto; verifica hashes si el manifiesto los declara."""
    data = Path(path).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("El archivo no es un ZIP válido o está incompleto. Vuelve a descargarlo o comprimirlo.") from exc
    with archive:
        members = [i for i in archive.infolist() if not i.is_dir()
                   and "__MACOSX" not in PurePosixPath(i.filename).parts]

        def read_member(basename: str) -> bytes:
            matches = [i for i in members if PurePosixPath(i.filename).name == basename]
            if len(matches) != 1:
                raise ValueError(f"Se esperaba una copia de {basename} en el ZIP; encontradas: {len(matches)}")
            if matches[0].file_size > MAX_MEMBER_BYTES:
                raise ValueError(f"{basename} supera 100 MB")
            return archive.read(matches[0])

        manifest = json.loads(read_member("source_manifest.json"))
        tables = {}
        for name in REQUIRED_TABLES:
            payload = read_member(name)
            expected = manifest.get("outputs", {}).get(name, {}).get("sha256")
            if expected and hashlib.sha256(payload).hexdigest() != expected:
                raise ValueError(f"Hash distinto al manifiesto: {name}")
            tables[name] = pd.read_csv(io.BytesIO(payload), dtype={"county_fips": "string"})
    return RawData(tables, manifest, sha)


def _clean_table(raw: RawData, name: str, quality: list[dict]) -> pd.DataFrame:
    d = raw.tables[name].copy()  # nunca se toca el original
    d["county_fips"] = d.county_fips.str.strip().str.zfill(5)
    valid = (d.county_fips.str.fullmatch(r"\d{5}", na=False)
             & ~d.county_fips.str.endswith("000", na=False)
             & d.county_fips.str[:2].isin(STATE_CODES))
    quality.append({"tabla": name, "filas_originales": int(len(d)), "excluidas_geografia": int((~valid).sum())})
    d = d.loc[valid].copy()
    d["year"] = pd.to_numeric(d.year, errors="raise").astype(int)
    if d.duplicated(["county_fips", "year"]).any():
        raise ValueError(f"Claves condado-año repetidas en {name}")
    return d


def join_sources(storms, claims, fema, last_complete_year):
    """Unión externa validada uno a uno. Las ausencias quedan como NaN (no como cero)."""
    history = storms[["county_fips", "year"] + STORM_COLS].merge(
        claims[["county_fips", "year"] + CLAIM_COLS], on=["county_fips", "year"], how="outer", validate="one_to_one"
    ).merge(fema[["county_fips", "year"] + FEMA_COLS], on=["county_fips", "year"], how="outer", validate="one_to_one")
    return history.loc[history.year <= last_complete_year].copy()


def clean(raw: RawData, last_complete_year: int) -> CleanData:
    quality: list[dict] = []
    storms = _clean_table(raw, "storm_events_county_year.csv", quality)
    claims = _clean_table(raw, "nfip_claims_county_year.csv", quality)
    fema = _clean_table(raw, "fema_declarations_county_year.csv", quality)
    for col in ["storm_event_count", "flood_related_event_count"]:
        if storms[col].isna().any() or (storms[col] < 0).any():
            raise ValueError(f"Conteo inválido en NOAA: {col}")
    if not (storms.flood_related_event_count <= storms.storm_event_count).all():
        raise ValueError("Hay más eventos relacionados que eventos totales en NOAA")
    claims["nfip_negative_adjustment"] = (claims.nfip_paid_loss_usd < 0).astype(int)
    claims.loc[claims.nfip_paid_loss_usd < 0, "nfip_paid_loss_usd"] = np.nan
    history = join_sources(storms, claims, fema, last_complete_year)
    return CleanData(storms, claims, fema, history, quality)


def restrict_geography(data: CleanData, policy: dict, last_complete_year: int) -> CleanData:
    """Aplica la política v2 antes de construir etiquetas y variables. No reasigna eventos por nombre."""
    allowed = set(policy["allowed_fips"])
    quarantine = {(c["county_fips"], int(c["year"])) for c in policy["quarantine_county_year"]}
    removed_parts = []

    def apply(frame, source):
        permitted = frame.county_fips.isin(allowed)
        disputed = pd.Series([(f, int(y)) in quarantine for f, y in zip(frame.county_fips, frame.year)],
                             index=frame.index, dtype=bool)
        removed = frame.loc[~permitted | disputed, ["county_fips", "year"]].copy()
        removed["source"] = source
        removed["reason"] = ["fuera_catalogo_actual" if f not in allowed else "conflicto_nombre_NOAA_2025"
                             for f in removed.county_fips]
        removed_parts.append(removed)
        return frame.loc[permitted & ~disputed].copy()

    storms = apply(data.storms, "NOAA")
    claims = apply(data.claims, "NFIP")
    fema = apply(data.fema, "FEMA")
    history = join_sources(storms, claims, fema, last_complete_year)
    exclusions = pd.concat(removed_parts, ignore_index=True)
    assert storms.county_fips.isin(allowed).all()
    return CleanData(storms, claims, fema, history, data.quality, exclusions)


def coverage_by_year(storms: pd.DataFrame) -> list[dict]:
    cov = storms.groupby("year").agg(filas=("county_fips", "size"),
                                     positivos=("flood_related_event_count", lambda s: int((s > 0).sum())))
    return [{"year": int(y), "filas": int(r.filas), "positivos": int(r.positivos),
             "proporcion_positiva": float(r.positivos / r.filas)} for y, r in cov.iterrows()]


def prepare_data(zip_path: Path, last_complete_year: int = 2025, policy: dict | None = None):
    raw = read_zip(zip_path)
    data = clean(raw, last_complete_year)
    data = restrict_geography(data, policy or load_geo_policy(), last_complete_year)
    return raw, data
