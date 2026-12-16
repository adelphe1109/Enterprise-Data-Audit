import pytest

from app.core.crypto import CryptoError, decrypt_secret, encrypt_secret
from app.core.exceptions import AuditError
from app.infrastructure.db.models.enums import DataSourceType
from app.infrastructure.db.models.source import DataSource, Dataset
from app.services.postgres_source_service import PostgresSourceService
from app.infrastructure.storage.local import LocalStorage

import app.core.config as cfg
from app.infrastructure.storage import local as local_storage


# --- Tests unitaires de chiffrement ---

def test_encrypt_decrypt_roundtrip():
    secret = "motdepasse-tres-sensible"
    ct = encrypt_secret(secret)
    assert ct != secret
    assert decrypt_secret(ct) == secret


def test_encrypt_produces_different_ciphertexts():
    """Fernet utilise un IV aléatoire : même plaintext → 2 ciphertexts distincts."""
    a = encrypt_secret("secret")
    b = encrypt_secret("secret")
    assert a != b
    assert decrypt_secret(a) == decrypt_secret(b) == "secret"


# --- Fixtures pour tests d'intégration ---

@pytest.fixture
def patched_settings(tmp_path, monkeypatch):
    """Redirige le storage vers tmp_path pour ne pas polluer le volume."""
    class S:
        storage_root = str(tmp_path)
        max_upload_mb = 10
        fernet_key = "ZmDfcTF7_60GrrY167zsiPd67pEvs0ouEkuFwDXD4wo="  # clé de test
    monkeypatch.setattr(cfg, "get_settings", lambda: S())
    monkeypatch.setattr(local_storage, "get_settings", lambda: S())


def test_create_source_persists_encrypted_password(db_session, patched_settings):
    svc = PostgresSourceService(db_session, LocalStorage())
    src = svc.create_source(
        name="pg_local",
        host="db", port=5432, database="audit",
        user="audit", password="audit",
    )
    assert src.id is not None
    assert src.source_type == DataSourceType.POSTGRES

    # Preuve directe : le password chiffré n'est PAS "audit"
    assert src.config["password_encrypted"] != "audit"
    # Et il se déchiffre correctement (round-trip de la clé Fernet)
    assert decrypt_secret(src.config["password_encrypted"]) == "audit"
    # Et il n'y a pas de clé "password" en clair dans config
    assert "password" not in src.config

def test_create_source_rejects_bad_credentials(db_session, patched_settings):
    svc = PostgresSourceService(db_session, LocalStorage())
    with pytest.raises(AuditError):
        svc.create_source(
            name="bad", host="db", port=5432, database="audit",
            user="audit", password="mauvais",
        )


def test_list_tables_returns_dataset_table(db_session, patched_settings):
    svc = PostgresSourceService(db_session, LocalStorage())
    src = svc.create_source(
        name="pg_local", host="db", port=5432, database="audit",
        user="audit", password="audit",
    )
    tables = svc.list_tables(src)
    names = {(t["schema"], t["name"]) for t in tables}
    assert ("public", "dataset") in names
    # Les schémas système sont exclus
    assert all(t["schema"] not in ("pg_catalog", "information_schema")
               for t in tables)


def test_snapshot_table_creates_parquet(db_session, patched_settings):
    svc = PostgresSourceService(db_session, LocalStorage())
    src = svc.create_source(
        name="pg_local", host="db", port=5432, database="audit",
        user="audit", password="audit",
    )
    ds = svc.snapshot_table(src, schema="public", table="dataset", row_limit=10)
    assert isinstance(ds, Dataset)
    assert ds.row_count >= 0
    assert len(ds.snapshot_hash) == 64
    from pathlib import Path
    assert Path(ds.storage_path).exists()


def test_snapshot_rejects_unlisted_table(db_session, patched_settings):
    svc = PostgresSourceService(db_session, LocalStorage())
    src = svc.create_source(
        name="pg_local", host="db", port=5432, database="audit",
        user="audit", password="audit",
    )
    with pytest.raises(AuditError):
        svc.snapshot_table(src, schema="public", table="pg_authid")  # existe pas ou pas exposé