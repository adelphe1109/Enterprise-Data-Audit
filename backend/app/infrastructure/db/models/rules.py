from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base
from app.infrastructure.db.models.base import (
    CreatedAtMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    sa_enum,
)
from app.infrastructure.db.models.enums import QualityDimension, Severity
from app.infrastructure.db.types import JSONType


class QualityRule(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "quality_rule"

    dataset_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    dimension: Mapped[QualityDimension] = mapped_column(
        sa_enum(QualityDimension), nullable=False
    )
    rule_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[Severity] = mapped_column(sa_enum(Severity), nullable=False)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)

    versions: Mapped[list["RuleVersion"]] = relationship(
        back_populates="rule", cascade="all, delete-orphan",
        order_by="RuleVersion.version",
    )

    __table_args__ = (
        Index("ix_quality_rule_dataset_id_is_active", "dataset_id", "is_active"),
    )


class RuleVersion(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """Version immuable. Un audit référence une version, pas une règle."""

    __tablename__ = "rule_version"

    rule_id: Mapped[UUID] = mapped_column(
        ForeignKey("quality_rule.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    rule: Mapped[QualityRule] = relationship(back_populates="versions")

    __table_args__ = (
        UniqueConstraint("rule_id", "version", name="uq_rule_version_rule_id_version"),
        Index("ix_rule_version_rule_id", "rule_id"),
    )