from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID
from app.domain.scoring.scorer import RuleOutcome, compute_scores

from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AuditError
from app.infrastructure.db.models.audit import Anomaly, AuditRuleResult, AuditRun
from app.infrastructure.db.models.enums import (
    AuditStatus,
    RuleResultStatus,
    Severity,
)
from app.infrastructure.db.models.source import Dataset
from app.services.rule_evaluation_service import RuleEvaluationService
from app.services.rule_service import RuleService


class AuditService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.rule_service = RuleService(db)
        self.evaluation = RuleEvaluationService()

    # --- création + exécution (synchrone) ---

    def create_and_execute(
        self, dataset_id: UUID, *, sample_limit: int | None = None
    ) -> AuditRun:
        audit = self._create_queued(dataset_id)
        self._execute(audit.id, sample_limit=sample_limit)
        self.db.refresh(audit)
        return audit

    def _create_queued(self, dataset_id: UUID) -> AuditRun:
        dataset = self.db.get(Dataset, dataset_id)
        if dataset is None:
            raise AuditError("Dataset introuvable.")
        audit = AuditRun(dataset_id=dataset_id, status=AuditStatus.QUEUED)
        self.db.add(audit)
        self.db.commit()
        self.db.refresh(audit)
        return audit

    def _execute(
        self, audit_run_id: UUID, *, sample_limit: int | None = None
    ) -> None:
        audit = self.db.get(AuditRun, audit_run_id)
        if audit is None:
            raise AuditError("AuditRun introuvable.")

        audit.status = AuditStatus.RUNNING
        audit.started_at = datetime.now(timezone.utc)
        self.db.commit()

        try:
            dataset = self.db.get(Dataset, audit.dataset_id)
            if dataset is None:
                raise AuditError("Dataset introuvable au moment de l'exécution.")
            if not Path(dataset.storage_path).exists():
                raise AuditError(
                    f"Fichier Parquet manquant : {dataset.storage_path}"
                )

            rules = self.rule_service.get_active_rules_for_audit(dataset.id)
            audit.total_rules = len(rules)

            passed = failed = error = 0
            outcomes: list[RuleOutcome] = []

            for rule, version in rules:
                context = self._build_context(rule, version)
                result = self.evaluation.evaluate(
                    dataset, rule, version,
                    sample_limit=sample_limit or 500,
                    context=context,
                )

                arr = AuditRuleResult(
                    audit_run_id=audit.id,
                    rule_version_id=version.id,
                    status=result.status,
                    rows_checked=result.rows_checked,
                    rows_failed=result.rows_failed,
                    failure_rate=result.failure_rate,
                    duration_ms=result.duration_ms,
                    anomaly_count=result.rows_failed,
                    anomalies_truncated=result.anomalies_truncated,
                    error_message=(
                        result.details.get("error")
                        if result.status == RuleResultStatus.ERROR
                        else None
                    ),
                    details=result.details,
                )
                self.db.add(arr)
                self.db.flush()

                for a in result.anomalies:
                    self.db.add(Anomaly(
                        audit_rule_result_id=arr.id,
                        row_index=a["row_index"],
                        column_name=a.get("column_name"),
                        detected_value=a.get("detected_value"),
                        expected_value=a.get("expected_value"),
                        message=a["message"],
                    ))

                if result.status == RuleResultStatus.PASSED:
                    passed += 1
                elif result.status == RuleResultStatus.FAILED:
                    failed += 1
                elif result.status == RuleResultStatus.ERROR:
                    error += 1

                outcomes.append(RuleOutcome(
                    dimension=rule.dimension.value,
                    severity=rule.severity,
                    status=result.status,
                ))

            scores = compute_scores(outcomes)

            audit.passed_rules = passed
            audit.failed_rules = failed
            audit.error_rules = error
            audit.executed_rules = passed + failed  # ERROR n'est pas "exécutée"
            audit.coverage_rate = (
                audit.executed_rules / audit.total_rules
                if audit.total_rules else 0.0
            )
            audit.global_score = scores["global_score"]
            audit.summary = {
                "by_dimension": scores["by_dimension"],
                "total_rows": dataset.row_count,
            }
            audit.status = AuditStatus.COMPLETED
            audit.finished_at = datetime.now(timezone.utc)
            self.db.commit()
        except Exception as e:
            self.db.rollback()
            audit = self.db.get(AuditRun, audit_run_id)
            if audit is not None:
                audit.status = AuditStatus.FAILED
                audit.error_message = f"{type(e).__name__}: {e}"
                audit.finished_at = datetime.now(timezone.utc)
                self.db.commit()
            raise

    def _build_context(self, rule, version) -> dict | None:
        """Résout le contexte d'évaluation (ex. Parquet de référence)."""
        if rule.rule_type != "referential_integrity.foreign_key_exists":
            return None
        ref_id = version.params.get("reference_dataset_id")
        if not ref_id:
            return None
        ref_ds = self.db.get(Dataset, ref_id)
        if ref_ds is None:
            return None
        ref_path = Path(ref_ds.storage_path)
        if not ref_path.exists():
            return None
        return {"reference_parquet_path": str(ref_path)}

    # --- lecture ---

    def get_audit(self, audit_run_id: UUID) -> AuditRun:
        audit = (
            self.db.query(AuditRun)
            .options(joinedload(AuditRun.results))
            .filter(AuditRun.id == audit_run_id)
            .first()
        )
        if audit is None:
            raise AuditError("AuditRun introuvable.")
        return audit

    def list_audits_for_dataset(self, dataset_id: UUID) -> list[AuditRun]:
        return (
            self.db.query(AuditRun)
            .filter(AuditRun.dataset_id == dataset_id)
            .order_by(AuditRun.created_at.desc())
            .all()
        )

    def get_result(self, result_id: UUID) -> AuditRuleResult:
        result = self.db.get(AuditRuleResult, result_id)
        if result is None:
            raise AuditError("AuditRuleResult introuvable.")
        return result