from dataclasses import dataclass, field
from typing import Any

from app.infrastructure.db.models.enums import RuleResultStatus


@dataclass
class EvaluationResult:
    status: RuleResultStatus
    rows_checked: int
    rows_failed: int
    duration_ms: int
    details: dict[str, Any] = field(default_factory=dict)
    anomalies: list[dict[str, Any]] = field(default_factory=list)

    @property
    def failure_rate(self) -> float:
        if self.rows_checked == 0:
            return 0.0
        return self.rows_failed / self.rows_checked

    @property
    def anomalies_truncated(self) -> bool:
        return len(self.anomalies) < self.rows_failed