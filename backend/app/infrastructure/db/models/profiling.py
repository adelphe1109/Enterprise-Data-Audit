from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base
from app.infrastructure.db.models.base import CreatedAtMixin, UUIDPrimaryKeyMixin
from app.infrastructure.db.types import JSONType


class DatasetProfile(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "dataset_profile"

    dataset_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False
    )
    row_count: Mapped[int] = mapped_column(nullable=False)
    column_count: Mapped[int] = mapped_column(nullable=False)
    duplicate_row_count: Mapped[int] = mapped_column(nullable=False, default=0)
    duplicate_row_rate: Mapped[float] = mapped_column(nullable=False, default=0.0)
    profiler_version: Mapped[str] = mapped_column(String(20), nullable=False)

    columns: Mapped[list["ColumnProfile"]] = relationship(
        back_populates="dataset_profile", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_dataset_profile_dataset_id", "dataset_id"),
    )


class ColumnProfile(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "column_profile"

    dataset_profile_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset_profile.id", ondelete="CASCADE"), nullable=False
    )
    column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[int] = mapped_column(nullable=False)
    inferred_type: Mapped[str] = mapped_column(String(50), nullable=False)
    type_confidence: Mapped[float] = mapped_column(nullable=False, default=0.0)
    is_nullable: Mapped[bool] = mapped_column(nullable=False, default=True)
    null_count: Mapped[int] = mapped_column(nullable=False, default=0)
    null_rate: Mapped[float] = mapped_column(nullable=False, default=0.0)
    distinct_count: Mapped[int] = mapped_column(nullable=False, default=0)
    unique_rate: Mapped[float] = mapped_column(nullable=False, default=0.0)
    min_value: Mapped[str | None] = mapped_column(String(500), nullable=True)
    max_value: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mean: Mapped[float | None] = mapped_column(nullable=True)
    std_dev: Mapped[float | None] = mapped_column(nullable=True)
    outlier_count: Mapped[int] = mapped_column(nullable=False, default=0)
    outlier_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # JSONB : percentiles, top values, formats suspects...
    stats: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)

    dataset_profile: Mapped[DatasetProfile] = relationship(back_populates="columns")

    __table_args__ = (
        Index("ix_column_profile_dataset_profile_id", "dataset_profile_id"),
    )