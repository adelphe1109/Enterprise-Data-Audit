from pathlib import Path
from typing import Any

import duckdb
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.schemas.datasets import DatasetResponse, PreviewColumn, PreviewResponse
from app.infrastructure.db.models.enums import DataSourceType
from app.infrastructure.db.models.source import Dataset
from app.infrastructure.db.session import get_db
from app.infrastructure.storage.local import LocalStorage
from app.services.import_service import ImportService

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


@router.post("/import", response_model=DatasetResponse, status_code=201)
async def import_dataset(
    file: UploadFile = File(...),
    source_type: DataSourceType | None = Form(default=None),
    db: Session = Depends(get_db),
) -> Dataset:
    service = ImportService(db=db, storage=LocalStorage())
    dataset = await service.import_file(file, source_type)
    return dataset


@router.get("", response_model=list[DatasetResponse])
def list_datasets(db: Session = Depends(get_db)) -> list[Dataset]:
    return list(db.query(Dataset).order_by(Dataset.created_at.desc()).all())


@router.get("/{dataset_id}", response_model=DatasetResponse)
def get_dataset(dataset_id: str, db: Session = Depends(get_db)) -> Dataset:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset introuvable.")
    return dataset


@router.get("/{dataset_id}/preview", response_model=PreviewResponse)
def preview_dataset(
    dataset_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> PreviewResponse:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset introuvable.")
    path = Path(dataset.storage_path)
    if not path.exists():
        raise HTTPException(status_code=500, detail="Fichier Parquet manquant.")

    offset = (page - 1) * page_size
    con = duckdb.connect()
    try:
        # Échappe les quotes dans le chemin pour éviter toute injection
        escaped = str(path).replace("'", "''")
        schema_cur = con.execute(
            f"DESCRIBE SELECT * FROM read_parquet('{escaped}')"
        )
        columns = [
            PreviewColumn(name=row[0], type=str(row[1]))
            for row in schema_cur.fetchall()
        ]
        rows_cur = con.execute(
            f"SELECT * FROM read_parquet('{escaped}') LIMIT {page_size} OFFSET {offset}"
        )
        colnames = [d[0] for d in rows_cur.description]
        rows = [dict(zip(colnames, r)) for r in rows_cur.fetchall()]
    finally:
        con.close()

    total_rows = dataset.row_count
    total_pages = max(1, (total_rows + page_size - 1) // page_size)
    return PreviewResponse(
        columns=columns,
        rows=rows,
        page=page,
        page_size=page_size,
        total_rows=total_rows,
        total_pages=total_pages,
    )