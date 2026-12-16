from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PostgresConnectionInput(BaseModel):
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535, default=5432)
    database: str = Field(min_length=1, max_length=255)
    user: str = Field(min_length=1, max_length=255)
    # Le password est saisi en clair, jamais retourné.
    password: str = Field(min_length=1, max_length=1024)


class TestConnectionResult(BaseModel):
    ok: bool
    server_version: str
    duration_ms: int


class PostgresSourceCreate(PostgresConnectionInput):
    name: str = Field(min_length=1, max_length=255)


class PostgresSourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    source_type: str
    config: dict[str, Any]  # password_encrypted inclus, JAMAIS le clair
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TableColumnInfo(BaseModel):
    name: str
    type: str
    nullable: bool


class TableInfo(BaseModel):
    schema_name: str = Field(alias="schema")
    name: str
    row_estimate: int
    columns: list[TableColumnInfo]

    model_config = ConfigDict(populate_by_name=True)


class SnapshotRequest(BaseModel):
    schema_name: str = Field(alias="schema", min_length=1, max_length=255)
    table: str = Field(min_length=1, max_length=255)
    row_limit: int | None = Field(default=None, ge=1)

    model_config = ConfigDict(populate_by_name=True)