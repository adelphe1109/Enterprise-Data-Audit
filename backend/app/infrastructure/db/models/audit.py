from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db.base import Base
from app.infrastructure.db.models.base import (
    CreatedAtMixin,
    UUIDPrimaryKeyMixin,
    sa_enum,
)
from app.infrastructure.db.models.enums import AuditStatus, RuleResultStatus
from app.infrastructure.db.types import JSONType


class AuditRun(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "audit_run"

    dataset_id: Mapped[UUID] = mapped_column(
        ForeignKey("dataset.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[AuditStatus] = mapped_column(
        sa_enum(AuditStatus), nullable=False, default=AuditStatus.QUEUED
    )
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    global_score: Mapped[float | None] = mapped_column(nullable=True)
    coverage_rate: Mapped[float | None] = mapped_column(nullable=True)
    total_rules: Mapped[int | None] = mapped_column(nullable=True)
    executed_rules: Mapped[int | None] = mapped_column(nullable=True)
    passed_rules: Mapped[int | None] = mapped_column(nullable=True)
    failed_rules: Mapped[int | None] = mapped_column(nullable=True)
    error_rules: Mapped[int | None] = mapped_column(nullable=True)
    summary: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    results: Mapped[list["AuditRuleResult"]] = relationship(
        back_populates="audit_run", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_audit_run_dataset_id_created_at", "dataset_id", "created_at"),
        Index("ix_audit_run_status", "status"),
    )


class AuditRuleResult(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    __tablename__ = "audit_rule_result"

    audit_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("audit_run.id", ondelete="CASCADE"), nullable=False
    )
    # RESTRICT : interdit de supprimer une version de règle référencée par un audit.
    rule_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("rule_version.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[RuleResultStatus] = mapped_column(
        sa_enum(RuleResultStatus), nullable=False
    )
    rows_checked: Mapped[int] = mapped_column(nullable=False, default=0)
    rows_failed: Mapped[int] = mapped_column(nullable=False, default=0)
    failure_rate: Mapped[float] = mapped_column(nullable=False, default=0.0)
    duration_ms: Mapped[int] = mapped_column(nullable=False, default=0)
    anomaly_count: Mapped[int] = mapped_column(nullable=False, default=0)
    anomalies_truncated: Mapped[bool] = mapped_column(nullable=False, default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )

    audit_run: Mapped[AuditRun] = relationship(back_populates="results")
    anomalies: Mapped[list["Anomaly"]] = relationship(
        back_populates="rule_result", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_audit_rule_result_audit_run_id", "audit_run_id"),
        Index("ix_audit_rule_result_rule_version_id", "rule_version_id"),
    )


class Anomaly(Base, UUIDPrimaryKeyMixin, CreatedAtMixin):
    """Échantillon borné d'anomalies (N max configurable, ex. 500)."""

    __tablename__ = "anomaly"

    audit_rule_result_id: Mapped[UUID] = mapped_column(
        ForeignKey("audit_rule_result.id", ondelete="CASCADE"), nullable=False
    )
    row_index: Mapped[int] = mapped_column(nullable=False)
    column_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detected_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    rule_result: Mapped[AuditRuleResult] = relationship(back_populates="anomalies")

    __table_args__ = (
        Index("ix_anomaly_audit_rule_result_id", "audit_rule_result_id"),
    )