from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

from app.domain.profiling.profiler import Profiler
from app.infrastructure.db.models.enums import DataSourceType
from app.infrastructure.db.models.profiling import ColumnProfile, DatasetProfile
from app.infrastructure.db.models.source import DataSource, Dataset
from app.services.profiling_service import ProfilingService


def _make_parquet(tmp_path: Path, df: pd.DataFrame, name: str = "test.parquet") -> Path:
    p = tmp_path / name
    df.to_parquet(p, index=False)
    return p


@pytest.fixture
def simple_df():
    return pd.DataFrame({
        "id": [1, 2, 3, 1, 5],  # ligne 0 = ligne 3 : Alice, 30, 50000, id=1
        "name": ["Alice", "Bob", "Charlie", "Alice", "David"],
        "age": [30, 25, None, 30, 40],
        "salary": [50000.0, 45000.0, 50000.0, 50000.0, 60000.0],
    })


# --- Tests unitaires du Profiler (sans DB) ---

def test_profiler_basic_stats(tmp_path, simple_df):
    p = _make_parquet(tmp_path, simple_df)
    profile = Profiler().profile(p)

    assert profile["row_count"] == 5
    assert profile["column_count"] == 4
    # Ligne 0 == ligne 3 (id=1, Alice, 30, 50000) → 1 duplicate row
    assert profile["duplicate_row_count"] == 1
    assert profile["duplicate_row_rate"] == pytest.approx(0.2)

    by_name = {c["column_name"]: c for c in profile["columns"]}

    # id : 4 valeurs distinctes (1, 2, 3, 5), 0 null → unique_rate = 4/5
    assert by_name["id"]["null_count"] == 0
    assert by_name["id"]["distinct_count"] == 4
    assert by_name["id"]["unique_rate"] == pytest.approx(0.8)
    assert by_name["id"]["min_value"] == "1"
    assert by_name["id"]["max_value"] == "5"

    # name : 4 valeurs distinctes, 0 null → unique_rate = 4/5
    assert by_name["name"]["distinct_count"] == 4
    assert by_name["name"]["unique_rate"] == pytest.approx(0.8)

    # age : 1 null, 3 distinctes (30, 25, 40) → unique_rate = 3/4
    assert by_name["age"]["null_count"] == 1
    assert by_name["age"]["null_rate"] == pytest.approx(0.2)
    assert by_name["age"]["distinct_count"] == 3
    assert by_name["age"]["unique_rate"] == pytest.approx(0.75)

    # salary : moyenne = 51000
    assert by_name["salary"]["mean"] == pytest.approx(51000.0)
    assert by_name["salary"]["std_dev"] > 0

def test_profiler_handles_all_null_column(tmp_path):
    df = pd.DataFrame({"a": [1, 2, 3], "empty": [None, None, None]})
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    by_name = {c["column_name"]: c for c in profile["columns"]}

    assert by_name["empty"]["null_count"] == 3
    assert by_name["empty"]["null_rate"] == pytest.approx(1.0)
    assert by_name["empty"]["distinct_count"] == 0
    # Pas de division par zéro : non_null_count == 0 → unique_rate = 0.0
    assert by_name["empty"]["unique_rate"] == 0.0


def test_profiler_duplicate_detection_with_nulls(tmp_path):
    # Deux lignes identiques contenant NULL : DuckDB DISTINCT les traite égales
    df = pd.DataFrame({
        "a": [1, 1, 2],
        "b": [None, None, "x"],
    })
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    assert profile["duplicate_row_count"] == 1


# --- Tests d'intégration service + persistance ---

def _seed_dataset(db_session, tmp_path, df: pd.DataFrame, source_type=DataSourceType.CSV):
    parquet = _make_parquet(tmp_path, df)
    src = DataSource(
        name="test_src", source_type=source_type, config={},
    )
    db_session.add(src)
    db_session.flush()
    ds = Dataset(
        data_source_id=src.id,
        name="test_ds",
        storage_path=str(parquet),
        snapshot_hash="a" * 64,
        row_count=len(df),
        column_count=len(df.columns),
        extra_metadata={"type_report": {
            "id": {"inferred_type": "integer", "confidence": 1.0},
            "name": {"inferred_type": "string", "confidence": 1.0},
            "age": {"inferred_type": "integer", "confidence": 0.8},
            "salary": {"inferred_type": "float", "confidence": 1.0},
        }},
    )
    db_session.add(ds)
    db_session.flush()
    return ds


def test_service_persists_profile_and_columns(db_session, tmp_path, simple_df):
    ds = _seed_dataset(db_session, tmp_path, simple_df)
    svc = ProfilingService(db_session)
    profile = svc.profile_dataset(ds.id)

    assert profile.id is not None
    assert profile.row_count == 5
    assert profile.column_count == 4
    assert len(profile.columns) == 4

    by_name = {c.column_name: c for c in profile.columns}
    assert by_name["id"].inferred_type == "integer"
    assert by_name["salary"].inferred_type == "float"
    assert by_name["age"].type_confidence == pytest.approx(0.8)
    assert by_name["age"].null_count == 1


def test_service_falls_back_to_duckdb_type_when_no_report(db_session, tmp_path, simple_df):
    """Snapshot PG : pas de type_report → on dérive du type DuckDB."""
    ds = _seed_dataset(db_session, tmp_path, simple_df)
    ds.extra_metadata = {}  # simule un dataset postgres sans report
    db_session.flush()

    svc = ProfilingService(db_session)
    profile = svc.profile_dataset(ds.id)

    by_name = {c.column_name: c for c in profile.columns}
    assert by_name["id"].inferred_type == "integer"      # BIGINT → integer
    assert by_name["salary"].inferred_type == "float"    # DOUBLE → float
    assert by_name["age"].inferred_type == "float"       # DOUBLE (col avec null → double)
    assert by_name["name"].inferred_type == "string"     # VARCHAR → string
    assert by_name["id"].stats["duckdb_type"] == "BIGINT"


def _seed_dataset_generic(db_session, tmp_path, df, source_type=DataSourceType.CSV):
    """Seed sans type_report hardcodé : types inférés depuis les dtypes pandas."""
    parquet = _make_parquet(tmp_path, df)
    type_report = {}
    for col in df.columns:
        dtype = df[col].dtype
        if dtype.kind in ("i", "u"):
            t = "integer"
        elif dtype.kind == "f":
            t = "float"
        elif dtype == bool or dtype.name == "boolean":
            t = "boolean"
        else:
            t = "string"
        type_report[col] = {"inferred_type": t, "confidence": 1.0}

    src = DataSource(name="test_src", source_type=source_type, config={})
    db_session.add(src)
    db_session.flush()
    ds = Dataset(
        data_source_id=src.id,
        name="test_ds",
        storage_path=str(parquet),
        snapshot_hash="a" * 64,
        row_count=len(df),
        column_count=len(df.columns),
        extra_metadata={"type_report": type_report},
    )
    db_session.add(ds)
    db_session.flush()
    return ds


# --- Outliers IQR ---

def test_profiler_outlier_iqr_detection(tmp_path):
    # 10 valeurs ~10-14, une 1000 : outlier évident
    df = pd.DataFrame({"value": [10.0, 11.0, 12.0, 13.0, 14.0,
                                  10.0, 11.0, 12.0, 13.0, 1000.0]})
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    assert col["outlier_count"] == 1
    assert col["outlier_method"] == "iqr"
    assert col["stats"]["iqr"]["upper"] < 1000
    assert col["stats"]["percentiles"]["p50"] == pytest.approx(12.0)


def test_profiler_no_outlier_for_clean_data(tmp_path):
    df = pd.DataFrame({"value": [10.0, 11.0, 12.0, 13.0, 14.0]})
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    assert col["outlier_count"] == 0
    assert col["outlier_method"] == "iqr"  # méthode utilisée même si 0 outlier


def test_profiler_no_outlier_stats_on_strings(tmp_path):
    df = pd.DataFrame({"name": ["Alice", "Bob", "Charlie"]})
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    assert col["outlier_count"] == 0
    assert col["outlier_method"] is None
    assert "iqr" not in col["stats"]
    assert "percentiles" not in col["stats"]


# --- Formats suspects ---

def test_profiler_suspicious_email(tmp_path):
    df = pd.DataFrame({
        "email": ["a@b.com", "c@d.com", "not-an-email", "e@f.com"],
    })
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    formats = col["stats"].get("suspicious_formats", [])
    email = next((s for s in formats if s["pattern"] == "email"), None)
    assert email is not None
    assert email["matching"] == 3
    assert email["non_matching"] == 1


def test_profiler_clean_email_no_finding(tmp_path):
    df = pd.DataFrame({
        "email": ["a@b.com", "c@d.com", "e@f.com", "g@h.com"],
    })
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    formats = col["stats"].get("suspicious_formats", [])
    assert next((s for s in formats if s["pattern"] == "email"), None) is None


def test_profiler_mixed_date_formats(tmp_path):
    df = pd.DataFrame({
        "date": ["2024-01-15", "2024-02-20", "15/03/2024", "2024-04-01"],
    })
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    formats = col["stats"].get("suspicious_formats", [])
    date = next((s for s in formats if s["pattern"] == "mixed_date_formats"), None)
    assert date is not None
    assert date["iso_count"] == 3
    assert date["non_iso_count"] == 1


def test_profiler_pure_iso_dates_no_finding(tmp_path):
    df = pd.DataFrame({
        "date": ["2024-01-15", "2024-02-20", "2024-03-15", "2024-04-01"],
    })
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    formats = col["stats"].get("suspicious_formats", [])
    assert next((s for s in formats if "date" in s["pattern"]), None) is None


def test_profiler_pure_non_iso_dates_flagged(tmp_path):
    df = pd.DataFrame({
        "date": ["15/01/2024", "20/02/2024", "15/03/2024", "01/04/2024"],
    })
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    formats = col["stats"].get("suspicious_formats", [])
    date = next((s for s in formats if s["pattern"] == "non_iso_dates"), None)
    assert date is not None
    assert date["non_iso_count"] == 4


def test_profiler_leading_zeros_mixed(tmp_path):
    df = pd.DataFrame({"code": ["00123", "00456", "00789", "123"]})
    p = _make_parquet(tmp_path, df)
    profile = Profiler().profile(p)
    col = profile["columns"][0]
    formats = col["stats"].get("suspicious_formats", [])
    lz = next((s for s in formats if s["pattern"] == "leading_zeros"), None)
    assert lz is not None
    assert lz["matching"] == 3
    assert lz["non_matching"] == 1


# --- Persistance service (vérifie le passage des nouveaux champs) ---

def test_service_persists_outlier_and_suspicious(db_session, tmp_path):
    df = pd.DataFrame({
        "value": [10.0, 11.0, 12.0, 13.0, 14.0, 1000.0],
        "email": ["a@b.com", "c@d.com", "not-an-email",
                  "e@f.com", "g@h.com", "i@j.com"],
    })
    ds = _seed_dataset_generic(db_session, tmp_path, df)
    svc = ProfilingService(db_session)
    profile = svc.profile_dataset(ds.id)

    by_name = {c.column_name: c for c in profile.columns}

    assert by_name["value"].outlier_count == 1
    assert by_name["value"].outlier_method == "iqr"
    assert by_name["value"].stats["iqr"]["upper"] < 1000

    email_formats = by_name["email"].stats.get("suspicious_formats", [])
    email_finding = next((s for s in email_formats if s["pattern"] == "email"), None)
    assert email_finding is not None
    assert email_finding["non_matching"] == 1