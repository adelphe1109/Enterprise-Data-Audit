from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class DimensionAggregate(BaseModel):
    score: float | None
    executable_rules: int
    total_rules: int
    failed_rules: int
    failed_rows: int


class DashboardOverviewResponse(BaseModel):
    total_datasets: int
    datasets_with_audit: int
    total_audits: int
    global_score: float | None
    coverage_rate: float | None
    by_dimension: dict[str, DimensionAggregate]
    total_rules: int
    passed_rules: int
    failed_rules: int
    error_rules: int
    total_anomalies_detected: int
    anomalies_by_severity: dict[str, int]


class RankingItem(BaseModel):
    dataset_id: UUID
    dataset_name: str
    latest_audit_id: UUID | None
    latest_audit_created_at: datetime | None
    global_score: float | None
    coverage_rate: float | None
    passed_rules: int | None
    failed_rules: int | None
    error_rules: int | None


class EvolutionPoint(BaseModel):
    audit_id: UUID
    created_at: datetime
    global_score: float | None
    coverage_rate: float | None
    passed_rules: int | None
    failed_rules: int | None
    error_rules: int | None
    total_rules: int | None


class ComparisonAuditRef(BaseModel):
    id: UUID
    created_at: datetime
    global_score: float | None
    coverage_rate: float | None


class DimensionDelta(BaseModel):
    score_a: float | None
    score_b: float | None
    delta: float | None


class RuleDiff(BaseModel):
    rule_id: UUID
    rule_name: str
    dimension: str
    severity: str
    status_a: str | None
    status_b: str | None
    rows_failed_a: int | None
    rows_failed_b: int | None
    delta_rows_failed: int
    change: str


class AuditComparisonResponse(BaseModel):
    audit_a: ComparisonAuditRef
    audit_b: ComparisonAuditRef
    delta_global_score: float | None
    delta_coverage_rate: float | None
    delta_by_dimension: dict[str, DimensionDelta]
    rule_diffs: list[RuleDiff]