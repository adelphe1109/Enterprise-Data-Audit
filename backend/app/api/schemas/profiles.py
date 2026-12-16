from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ColumnProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    column_name: str
    position: int
    inferred_type: str
    type_confidence: float
    is_nullable: bool
    null_count: int
    null_rate: float
    distinct_count: int
    unique_rate: float
    min_value: str | None
    max_value: str | None
    mean: float | None
    std_dev: float | None
    outlier_count: int
    outlier_method: str | None
    stats: dict[str, Any]


class DatasetProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    row_count: int
    column_count: int
    duplicate_row_count: int
    duplicate_row_rate: float
    profiler_version: str
    created_at: datetime
    columns: list[ColumnProfileResponse]


class DatasetProfileSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    row_count: int
    column_count: int
    duplicate_row_count: int
    duplicate_row_rate: float
    profiler_version: str
    created_at: datetime