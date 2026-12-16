from io import BytesIO
from pathlib import Path

from app.infrastructure.db.models.enums import DataSourceType
from app.infrastructure.db.models.source import DataSource, Dataset
from app.infrastructure.db.models.enums import AuditStatus  # unused, garde pour import stable
from app.services.import_service import ImportService
from app.infrastructure.storage.local import LocalStorage
from tests.conftest import *  # noqa: F401,F403


CSV_CONTENT = b"a,b,c\n1,2.5,true\n2,3.5,false\n3,4.5,true\n"


def test_import_csv(db_session, tmp_path):
    # Isoler le storage dans tmp_path
    from app.infrastructure.storage import local as local_storage
    import app.core.config as cfg

    orig_get = cfg.get_settings
    cfg.get_settings = lambda: type("S", (), {
        "storage_root": str(tmp_path),
        "max_upload_mb": 10,
    })()
    local_storage.get_settings = cfg.get_settings
    try:
        service = ImportService(db=db_session, storage=LocalStorage())
        upload = _upload_from_bytes(CSV_CONTENT, "sample.csv")
        dataset = service.import_file_sync(upload, DataSourceType.CSV) if hasattr(
            service, "import_file_sync"
        ) else _run(service.import_file(upload, DataSourceType.CSV))

        assert dataset.id is not None
        assert dataset.row_count == 3
        assert dataset.column_count == 3

        db_session.expire_all()
        ds = db_session.get(Dataset, dataset.id)
        assert ds is not None
        assert Path(ds.storage_path).exists()

        source = db_session.get(DataSource, ds.data_source_id)
        assert source is not None
        assert source.source_type == DataSourceType.CSV
        assert source.config["original_filename"] == "sample.csv"

        report = ds.extra_metadata["type_report"]
        assert report["a"]["inferred_type"] == "integer"
        assert report["a"]["confidence"] == 1.0
        assert report["b"]["inferred_type"] == "float"
        assert report["c"]["inferred_type"] == "boolean"
    finally:
        cfg.get_settings = orig_get


def test_import_rejects_unknown_extension(db_session, tmp_path):
    from app.core.exceptions import DatasetImportError
    service = ImportService(db=db_session, storage=LocalStorage())
    upload = _upload_from_bytes(b"data", "file.txt")
    try:
        _run(service.import_file(upload, None))
        assert False, "une DatasetImportError était attendue"
    except DatasetImportError:
        pass


# --- helpers ---

def _upload_from_bytes(data: bytes, filename: str):
    from starlette.datastructures import UploadFile
    return UploadFile(file=BytesIO(data), filename=filename)


def _run(coro):
    import asyncio

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()