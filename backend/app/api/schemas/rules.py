from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.infrastructure.db.models.enums import Severity


class RuleCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    rule_type: str = Field(min_length=1, max_length=50)
    severity: Severity
    is_active: bool = True
    params: dict[str, Any]


class RuleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    severity: Severity | None = None
    is_active: bool | None = None
    params: dict[str, Any] | None = None
    change_reason: str | None = None


class RuleSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    name: str
    description: str | None
    dimension: str
    rule_type: str
    severity: str
    is_active: bool
    current_version: int
    created_at: datetime
    updated_at: datetime


class RuleDetailResponse(RuleSummaryResponse):
    params: dict[str, Any]


class RuleVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    rule_id: UUID
    version: int
    params: dict[str, Any]
    change_reason: str | None
    created_at: datetime


class RuleTypeSummary(BaseModel):
    rule_type: str
    dimension: str
    description: str
    params_schema: dict[str, Any]