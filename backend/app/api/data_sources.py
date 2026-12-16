from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.schemas.data_sources import (
    PostgresConnectionInput,
    PostgresSourceCreate,
    PostgresSourceResponse,
    SnapshotRequest,
    TableInfo,
    TestConnectionResult,
)
from app.api.schemas.datasets import DatasetResponse
from app.core.exceptions import AuditError
from app.infrastructure.connectors.postgres_connector import (
    PostgresAuthError,
    PostgresConnectionError,
    PostgresSourceNotFoundError,
)
from app.infrastructure.db.models.source import DataSource, Dataset
from app.infrastructure.db.session import get_db
from app.infrastructure.storage.local import LocalStorage
from app.services.postgres_source_service import PostgresSourceService

router = APIRouter(prefix="/api/data-sources", tags=["data-sources"])


@router.post("/postgres/test-connection", response_model=TestConnectionResult)
def test_postgres_connection(
    payload: PostgresConnectionInput,
    db: Session = Depends(get_db),
) -> dict:
    svc = PostgresSourceService(db=db, storage=LocalStorage())
    try:
        return svc.test_connection(
            host=payload.host, port=payload.port,
            database=payload.database, user=payload.user,
            password=payload.password,
        )
    except PostgresAuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e)) from e
    except PostgresSourceNotFoundError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except PostgresConnectionError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e


@router.post(
    "/postgres",
    response_model=PostgresSourceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_postgres_source(
    payload: PostgresSourceCreate,
    db: Session = Depends(get_db),
) -> DataSource:
    svc = PostgresSourceService(db=db, storage=LocalStorage())
    try:
        return svc.create_source(
            name=payload.name, host=payload.host, port=payload.port,
            database=payload.database, user=payload.user,
            password=payload.password,
        )
    except PostgresAuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(e)) from e
    except PostgresSourceNotFoundError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    except PostgresConnectionError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e


@router.get("/{source_id}/tables", response_model=list[TableInfo])
def list_postgres_tables(
    source_id: str,
    db: Session = Depends(get_db),
) -> list[dict]:
    source = db.get(DataSource, source_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source introuvable.")
    svc = PostgresSourceService(db=db, storage=LocalStorage())
    try:
        return svc.list_tables(source)
    except PostgresConnectionError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e


@router.post(
    "/{source_id}/snapshot",
    response_model=DatasetResponse,
    status_code=status.HTTP_201_CREATED,
)
def snapshot_postgres_table(
    source_id: str,
    payload: SnapshotRequest,
    db: Session = Depends(get_db),
) -> Dataset:
    source = db.get(DataSource, source_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source introuvable.")
    svc = PostgresSourceService(db=db, storage=LocalStorage())
    try:
        return svc.snapshot_table(
            source,
            schema=payload.schema_name,
            table=payload.table,
            row_limit=payload.row_limit,
        )
    except PostgresConnectionError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e