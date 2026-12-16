from dataclasses import dataclass
from typing import Any

from app.infrastructure.db.models.enums import RuleResultStatus, Severity

SEVERITY_WEIGHTS: dict[Severity, int] = {
    Severity.CRITICAL: 3,
    Severity.MAJOR: 2,
    Severity.MINOR: 1,
}


@dataclass(frozen=True)
class RuleOutcome:
    """Résultat minimal d'une règle, tel qu'attendu par compute_scores.

    Découplé des modèles SQLAlchemy : le scorer ne sait rien de la DB.
    """
    dimension: str
    severity: Severity
    status: RuleResultStatus


def compute_scores(outcomes: list[RuleOutcome]) -> dict[str, Any]:
    """
    Calcule le score global et les scores par dimension.

    Règles :
      - Poids par sévérité : critical=3, major=2, minor=1.
      - Score dimension = 100 × Σ(poids PASSED) / Σ(poids PASSED+FAILED).
      - ERROR et SKIPPED sont exclus du calcul de score (ni poids au
        numérateur, ni poids au dénominateur) mais comptent dans la
        couverture (executed / total) — voir AuditService.
      - Score global = moyenne pondérée des scores de dimensions par le
        nombre de règles exécutables de chaque dimension.
      - Dimension sans règle exécutable → score None (exclue du global).
      - Aucune règle exécutable au total → global None.

    Retourne :
        {
            "global_score": float | None,
            "by_dimension": {
                dim: {
                    "score": float | None,
                    "passed": int, "failed": int, "error": int, "skipped": int,
                    "executable_rules": int, "total_rules": int,
                    "passed_weight": int, "total_weight": int,
                }, ...
            }
        }
    """
    buckets: dict[str, dict[str, int]] = {}

    for o in outcomes:
        b = buckets.setdefault(o.dimension, {
            "passed": 0, "failed": 0, "error": 0, "skipped": 0,
            "passed_weight": 0, "total_weight": 0,
        })
        w = SEVERITY_WEIGHTS[o.severity]

        if o.status == RuleResultStatus.PASSED:
            b["passed"] += 1
            b["passed_weight"] += w
            b["total_weight"] += w
        elif o.status == RuleResultStatus.FAILED:
            b["failed"] += 1
            b["total_weight"] += w
        elif o.status == RuleResultStatus.ERROR:
            b["error"] += 1
        elif o.status == RuleResultStatus.SKIPPED:
            b["skipped"] += 1

    dimensions: dict[str, dict[str, Any]] = {}
    for dim, b in buckets.items():
        executable = b["passed"] + b["failed"]
        total = executable + b["error"] + b["skipped"]
        score = (
            100.0 * b["passed_weight"] / b["total_weight"]
            if b["total_weight"] > 0
            else None
        )
        dimensions[dim] = {
            "score": score,
            "passed": b["passed"],
            "failed": b["failed"],
            "error": b["error"],
            "skipped": b["skipped"],
            "executable_rules": executable,
            "total_rules": total,
            "passed_weight": b["passed_weight"],
            "total_weight": b["total_weight"],
        }

    weighted_sum = 0.0
    weight_sum = 0
    for d in dimensions.values():
        if d["score"] is not None:
            weighted_sum += d["score"] * d["executable_rules"]
            weight_sum += d["executable_rules"]

    global_score = weighted_sum / weight_sum if weight_sum > 0 else None

    return {"global_score": global_score, "by_dimension": dimensions}