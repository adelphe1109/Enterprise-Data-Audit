from typing import Any, Literal
from uuid import UUID
from pydantic import BaseModel, Field


class NotNullParams(BaseModel):
    column: str = Field(min_length=1, max_length=255)


class NotEmptyParams(BaseModel):
    column: str = Field(min_length=1, max_length=255)


class UniqueParams(BaseModel):
    column: str = Field(min_length=1, max_length=255)


class RegexParams(BaseModel):
    column: str = Field(min_length=1, max_length=255)
    pattern: str = Field(min_length=1, max_length=1000)
    case_sensitive: bool = True


class RangeParams(BaseModel):
    column: str = Field(min_length=1, max_length=255)
    min: float | None = None
    max: float | None = None
    inclusive: bool = True


class InSetParams(BaseModel):
    column: str = Field(min_length=1, max_length=255)
    values: list[Any] = Field(min_length=1)


class ComparisonParams(BaseModel):
    left_column: str = Field(min_length=1, max_length=255)
    right_column: str = Field(min_length=1, max_length=255)
    operator: Literal["<", "<=", "==", "!=", ">=", ">"]
    tolerance: float = Field(default=0.0, ge=0.0)


class DateOrderParams(BaseModel):
    earlier_column: str = Field(min_length=1, max_length=255)
    later_column: str = Field(min_length=1, max_length=255)
    allow_equal: bool = True


class ConditionalRequiredParams(BaseModel):
    condition_column: str = Field(min_length=1, max_length=255)
    condition_value: Any
    required_column: str = Field(min_length=1, max_length=255)

class ForeignKeyExistsParams(BaseModel):
    column: str = Field(min_length=1, max_length=255)
    reference_dataset_id: UUID
    reference_column: str = Field(min_length=1, max_length=255)