from pathlib import Path

from app.domain.rules.evaluators import DEFAULT_SAMPLE_LIMIT, EVALUATORS
from app.domain.rules.result import EvaluationResult
from app.infrastructure.db.models.enums import RuleResultStatus
from app.infrastructure.db.models.rules import QualityRule, RuleVersion
from app.infrastructure.db.models.source import Dataset


class RuleEvaluationService:
    def evaluate(
        self,
        dataset: Dataset,
        rule: QualityRule,
        version: RuleVersion,
        *,
        sample_limit: int = DEFAULT_SAMPLE_LIMIT,
        context: dict | None = None,
    ) -> EvaluationResult:
        evaluator = EVALUATORS.get(rule.rule_type)
        if evaluator is None:
            return EvaluationResult(
                status=RuleResultStatus.ERROR,
                rows_checked=0, rows_failed=0, duration_ms=0,
                details={"error": f"Aucun évaluateur pour rule_type={rule.rule_type!r}"},
            )
        return evaluator.evaluate(
            Path(dataset.storage_path),
            version.params,
            sample_limit,
            context=context,
        )