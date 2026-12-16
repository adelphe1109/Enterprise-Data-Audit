from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    data_source_id: UUID
    row_count: int
    column_count: int
    snapshot_hash: str
    created_at: datetime
    extra_metadata: dict[str, Any]


class PreviewColumn(BaseModel):
    name: str
    type: str


class PreviewResponse(BaseModel):
    columns: list[PreviewColumn]
    rows: list[dict[str, Any]]
    page: int
    page_size: int
    total_rows: int
    total_pages: int