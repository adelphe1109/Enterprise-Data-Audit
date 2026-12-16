from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base
from app.infrastructure.db.models.base import (
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    sa_enum,
)
from app.infrastructure.db.models.enums import DataSourceType
from app.infrastructure.db.types import JSONType


class DataSource(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "data_source"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[DataSourceType] = mapped_column(
        sa_enum(DataSourceType), nullable=False
    )
    # CSV/XLSX : {"original_filename": "..."}
    # POSTGRES : {"host": "...", "port": 5432, "database": "...",
    #             "user": "...", "password_encrypted": "<fernet>"}
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)

    datasets: Mapped[list["Dataset"]] = relationship(
        back_populates="data_source", cascade="all, delete-orphan"
    )


class Dataset(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """Snapshot immuable d'une source à un instant donné."""

    __tablename__ = "dataset"

    data_source_id: Mapped[UUID] = mapped_column(
        ForeignKey("data_source.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    row_count: Mapped[int] = mapped_column(nullable=False)
    column_count: Mapped[int] = mapped_column(nullable=False)
    extra_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )

    data_source: Mapped[DataSource] = relationship(back_populates="datasets")

    __table_args__ = (
        Index("ix_dataset_data_source_id", "data_source_id"),
        Index("ix_dataset_created_at", "created_at"),
    )