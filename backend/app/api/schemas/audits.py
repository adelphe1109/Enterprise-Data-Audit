from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AuditCreateRequest(BaseModel):
    sample_limit: int = Field(default=500, ge=1, le=5000)


class AnomalyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    row_index: int
    column_name: str | None
    detected_value: str | None
    expected_value: str | None
    message: str


class RuleResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    rule_version_id: UUID
    status: str
    rows_checked: int
    rows_failed: int
    failure_rate: float
    duration_ms: int
    anomaly_count: int
    anomalies_truncated: bool
    error_message: str | None
    details: dict[str, Any]
    created_at: datetime


class AuditResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    global_score: float | None
    coverage_rate: float | None
    total_rules: int | None
    executed_rules: int | None
    passed_rules: int | None
    failed_rules: int | None
    error_rules: int | None
    summary: dict[str, Any]
    error_message: str | None
    created_at: datetime


class AuditDetailResponse(AuditResponse):
    results: list[RuleResultResponse] = []


class AnomalyPageResponse(BaseModel):
    items: list[AnomalyResponse]
    page: int
    page_size: int
    total: int