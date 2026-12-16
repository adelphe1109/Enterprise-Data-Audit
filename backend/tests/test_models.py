import uuid

from app.infrastructure.db.models.enums import DataSourceType
from app.infrastructure.db.models.source import DataSource, Dataset
from app.infrastructure.db.repositories.data_source import DataSourceRepository


def test_create_data_source(db_session):
    repo = DataSourceRepository(db_session)
    src = DataSource(
        name="Test CSV",
        source_type=DataSourceType.CSV,
        config={"original_filename": "test.csv"},
    )
    repo.add(src)

    assert src.id is not None
    assert isinstance(src.id, uuid.UUID)

    fetched = repo.get(src.id)
    assert fetched is not None
    assert fetched.name == "Test CSV"
    assert fetched.source_type == DataSourceType.CSV
    # Vérifie que la valeur stockée est bien "csv" (pas "CSV")
    assert fetched.source_type.value == "csv"


def test_dataset_relationship(db_session):
    src = DataSource(name="Src", source_type=DataSourceType.CSV, config={})
    db_session.add(src)
    db_session.flush()

    ds = Dataset(
        data_source_id=src.id,
        name="ds1",
        storage_path="/data/ds1.parquet",
        snapshot_hash="a" * 64,
        row_count=100,
        column_count=5,
    )
    db_session.add(ds)
    db_session.flush()

    assert len(src.datasets) == 1
    assert src.datasets[0].name == "ds1"


def test_repository_list_active(db_session):
    repo = DataSourceRepository(db_session)
    repo.add(DataSource(name="A1", source_type=DataSourceType.CSV, config={}, is_active=True))
    repo.add(DataSource(name="A2", source_type=DataSourceType.CSV, config={}, is_active=True))
    repo.add(DataSource(name="Inactive", source_type=DataSourceType.CSV, config={}, is_active=False))

    actives = repo.list_active()
    assert len(actives) == 2
    assert all(s.is_active for s in actives)