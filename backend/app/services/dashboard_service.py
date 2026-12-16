from collections import defaultdict
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.exceptions import AuditError
from app.domain.scoring.scorer import SEVERITY_WEIGHTS
from app.infrastructure.db.models.audit import AuditRuleResult, AuditRun
from app.infrastructure.db.models.enums import AuditStatus, RuleResultStatus
from app.infrastructure.db.models.rules import QualityRule, RuleVersion
from app.infrastructure.db.models.source import Dataset


class DashboardService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- internes ---

    def _latest_audits(self) -> list[AuditRun]:
        """Dernier audit `completed` par dataset.

        On ordonne par `finished_at` (et non `created_at`) :
          - `created_at` est posé par `func.now()` → timestamp de début de
            transaction. Deux audits créés dans la même transaction ont le
            même `created_at`, et le tiebreaker `id DESC` (UUID4 aléatoire)
            donnerait un résultat non-déterministe.
          - `finished_at` est posé en Python (`datetime.now(UTC)`) → il
            diffère toujours entre deux audits successifs.
          - Pour un audit `completed`, `finished_at` est toujours non NULL.

        ROW_NUMBER() OVER (...) plutôt que DISTINCT ON : portable, non
        déprécié en SQLAlchemy 2.0, et utilise l'index
        `ix_audit_run_dataset_id_created_at`.
        """
        subq = (
            self.db.query(
                AuditRun.id.label("id"),
                func.row_number().over(
                    partition_by=AuditRun.dataset_id,
                    order_by=(
                        AuditRun.finished_at.desc(),
                        AuditRun.id.desc(),
                    ),
                ).label("rn"),
            )
            .filter(AuditRun.status == AuditStatus.COMPLETED)
            .subquery()
        )

        ids = [
            row[0]
            for row in self.db.query(subq.c.id)
            .filter(subq.c.rn == 1)
            .all()
        ]
        if not ids:
            return []
        return (
            self.db.query(AuditRun)
            .filter(AuditRun.id.in_(ids))
            .all()
        )
    # --- overview ---

    def overview(self) -> dict:
        latest = self._latest_audits()
        latest_ids = [a.id for a in latest]

        total_datasets = self.db.query(func.count(Dataset.id)).scalar() or 0
        total_audits = self.db.query(func.count(AuditRun.id)).scalar() or 0

        by_dim_passed_w: dict[str, int] = defaultdict(int)
        by_dim_total_w: dict[str, int] = defaultdict(int)
        by_dim_exec: dict[str, int] = defaultdict(int)
        by_dim_total: dict[str, int] = defaultdict(int)
        by_dim_failed: dict[str, int] = defaultdict(int)
        by_dim_failed_rows: dict[str, int] = defaultdict(int)

        total_passed = total_failed = total_error = total_rules = 0
        total_anomalies = 0
        anomalies_by_severity: dict[str, int] = defaultdict(int)

        if latest_ids:
            rows = (
                self.db.query(
                    AuditRuleResult.status,
                    AuditRuleResult.rows_failed,
                    AuditRuleResult.anomaly_count,
                    QualityRule.dimension,
                    QualityRule.severity,
                )
                .join(
                    RuleVersion,
                    AuditRuleResult.rule_version_id == RuleVersion.id,
                )
                .join(QualityRule, RuleVersion.rule_id == QualityRule.id)
                .filter(AuditRuleResult.audit_run_id.in_(latest_ids))
                .all()
            )
            for status, rows_failed, anomaly_count, dim, sev in rows:
                d = dim.value
                s = sev.value
                w = SEVERITY_WEIGHTS[sev]
                by_dim_total[d] += 1
                total_rules += 1

                if status == RuleResultStatus.PASSED:
                    by_dim_exec[d] += 1
                    by_dim_passed_w[d] += w
                    by_dim_total_w[d] += w
                    total_passed += 1
                elif status == RuleResultStatus.FAILED:
                    by_dim_exec[d] += 1
                    by_dim_total_w[d] += w
                    by_dim_failed[d] += 1
                    by_dim_failed_rows[d] += int(rows_failed or 0)
                    total_failed += 1
                elif status == RuleResultStatus.ERROR:
                    total_error += 1

                if anomaly_count:
                    total_anomalies += int(anomaly_count)
                    anomalies_by_severity[s] += int(anomaly_count)

        # Score global : moyenne pondérée par le nombre de règles exécutables
        weighted_sum = 0.0
        weight_count = 0
        by_dim_out: dict[str, dict] = {}
        for d in set(list(by_dim_total_w) + list(by_dim_total)):
            total_w = by_dim_total_w[d]
            passed_w = by_dim_passed_w[d]
            score = 100.0 * passed_w / total_w if total_w > 0 else None
            by_dim_out[d] = {
                "score": score,
                "executable_rules": by_dim_exec[d],
                "total_rules": by_dim_total[d],
                "failed_rules": by_dim_failed[d],
                "failed_rows": by_dim_failed_rows[d],
            }
            if score is not None:
                weighted_sum += score * by_dim_exec[d]
                weight_count += by_dim_exec[d]

        global_score = weighted_sum / weight_count if weight_count > 0 else None
        coverage = (
            (total_passed + total_failed) / total_rules
            if total_rules > 0 else None
        )

        return {
            "total_datasets": int(total_datasets),
            "datasets_with_audit": len(latest),
            "total_audits": int(total_audits),
            "global_score": global_score,
            "coverage_rate": coverage,
            "by_dimension": by_dim_out,
            "total_rules": total_rules,
            "passed_rules": total_passed,
            "failed_rules": total_failed,
            "error_rules": total_error,
            "total_anomalies_detected": total_anomalies,
            "anomalies_by_severity": dict(anomalies_by_severity),
        }

    # --- ranking ---

    def ranking(self, limit: int = 20) -> list[dict]:
        latest = self._latest_audits()
        if not latest:
            return []

        dataset_ids = [a.dataset_id for a in latest]
        datasets = {
            d.id: d
            for d in self.db.query(Dataset)
            .filter(Dataset.id.in_(dataset_ids)).all()
        }

        items: list[dict] = []
        for audit in latest:
            ds = datasets.get(audit.dataset_id)
            items.append({
                "dataset_id": audit.dataset_id,
                "dataset_name": ds.name if ds else "?",
                "latest_audit_id": audit.id,
                "latest_audit_created_at": audit.created_at,
                "global_score": audit.global_score,
                "coverage_rate": audit.coverage_rate,
                "passed_rules": audit.passed_rules,
                "failed_rules": audit.failed_rules,
                "error_rules": audit.error_rules,
            })

        # Worst first. None (pas de score) en dernier.
        items.sort(key=lambda x: (
            x["global_score"] is None,
            x["global_score"] if x["global_score"] is not None else 0.0,
        ))
        return items[:limit]

    # --- evolution ---

    def evolution(self, dataset_id: UUID) -> list[dict]:
        ds = self.db.get(Dataset, dataset_id)
        if ds is None:
            raise AuditError("Dataset introuvable.")

        audits = (
            self.db.query(AuditRun)
            .filter(
                AuditRun.dataset_id == dataset_id,
                AuditRun.status == AuditStatus.COMPLETED,
            )
            .order_by(AuditRun.created_at.asc())
            .all()
        )
        return [
            {
                "audit_id": a.id,
                "created_at": a.created_at,
                "global_score": a.global_score,
                "coverage_rate": a.coverage_rate,
                "passed_rules": a.passed_rules,
                "failed_rules": a.failed_rules,
                "error_rules": a.error_rules,
                "total_rules": a.total_rules,
            }
            for a in audits
        ]

    # --- compare ---

    def compare_audits(self, audit_a_id: UUID, audit_b_id: UUID) -> dict:
        a = self.db.get(AuditRun, audit_a_id)
        b = self.db.get(AuditRun, audit_b_id)
        if a is None or b is None:
            raise AuditError("Audit introuvable.")
        if a.dataset_id != b.dataset_id:
            raise AuditError(
                "Les deux audits doivent porter sur le même dataset."
            )

        ra = (
            self.db.query(AuditRuleResult)
            .filter_by(audit_run_id=a.id).all()
        )
        rb = (
            self.db.query(AuditRuleResult)
            .filter_by(audit_run_id=b.id).all()
        )

        version_ids = [r.rule_version_id for r in ra + rb]
        versions = {
            v.id: v
            for v in self.db.query(RuleVersion)
            .filter(RuleVersion.id.in_(version_ids)).all()
        }
        rule_ids = list({v.rule_id for v in versions.values()})
        rules = {
            r.id: r
            for r in self.db.query(QualityRule)
            .filter(QualityRule.id.in_(rule_ids)).all()
        }

        by_rule_a = {
            versions[r.rule_version_id].rule_id: r for r in ra
        }
        by_rule_b = {
            versions[r.rule_version_id].rule_id: r for r in rb
        }

        diffs: list[dict] = []
        for rid in set(by_rule_a) | set(by_rule_b):
            res_a = by_rule_a.get(rid)
            res_b = by_rule_b.get(rid)
            rule = rules.get(rid)

            if res_a is None and res_b is not None:
                change = "added"
            elif res_a is not None and res_b is None:
                change = "removed"
            elif res_a.status != res_b.status:
                change = "changed"
            else:
                change = "unchanged"

            failed_a = res_a.rows_failed if res_a else 0
            failed_b = res_b.rows_failed if res_b else 0

            diffs.append({
                "rule_id": rid,
                "rule_name": rule.name if rule else "?",
                "dimension": rule.dimension.value if rule else "?",
                "severity": rule.severity.value if rule else "?",
                "status_a": res_a.status.value if res_a else None,
                "status_b": res_b.status.value if res_b else None,
                "rows_failed_a": res_a.rows_failed if res_a else None,
                "rows_failed_b": res_b.rows_failed if res_b else None,
                "delta_rows_failed": failed_b - failed_a,
                "change": change,
            })

        dims_a = (a.summary or {}).get("by_dimension", {})
        dims_b = (b.summary or {}).get("by_dimension", {})
        delta_by_dim: dict[str, dict] = {}
        for d in set(dims_a) | set(dims_b):
            sa = dims_a.get(d, {}).get("score")
            sb = dims_b.get(d, {}).get("score")
            delta_by_dim[d] = {
                "score_a": sa,
                "score_b": sb,
                "delta": (sb - sa) if sa is not None and sb is not None else None,
            }

        delta_global = None
        if a.global_score is not None and b.global_score is not None:
            delta_global = b.global_score - a.global_score

        delta_cov = None
        if a.coverage_rate is not None and b.coverage_rate is not None:
            delta_cov = b.coverage_rate - a.coverage_rate

        return {
            "audit_a": {
                "id": a.id, "created_at": a.created_at,
                "global_score": a.global_score,
                "coverage_rate": a.coverage_rate,
            },
            "audit_b": {
                "id": b.id, "created_at": b.created_at,
                "global_score": b.global_score,
                "coverage_rate": b.coverage_rate,
            },
            "delta_global_score": delta_global,
            "delta_coverage_rate": delta_cov,
            "delta_by_dimension": delta_by_dim,
            "rule_diffs": diffs,
        }