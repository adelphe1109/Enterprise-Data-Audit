import pytest

from app.domain.scoring.scorer import RuleOutcome, compute_scores
from app.infrastructure.db.models.enums import RuleResultStatus, Severity


def _o(dim="completeness", sev=Severity.MAJOR, status=RuleResultStatus.PASSED):
    return RuleOutcome(dimension=dim, severity=sev, status=status)


# --- Cas de base ---

def test_all_passed_score_100():
    r = compute_scores([
        _o("completeness", Severity.MAJOR, RuleResultStatus.PASSED),
        _o("completeness", Severity.CRITICAL, RuleResultStatus.PASSED),
    ])
    assert r["global_score"] == pytest.approx(100.0)
    assert r["by_dimension"]["completeness"]["score"] == pytest.approx(100.0)


def test_all_failed_score_0():
    r = compute_scores([
        _o("completeness", Severity.MAJOR, RuleResultStatus.FAILED),
    ])
    assert r["global_score"] == pytest.approx(0.0)
    assert r["by_dimension"]["completeness"]["score"] == pytest.approx(0.0)


def test_mixed_same_severity_50():
    r = compute_scores([
        _o("completeness", Severity.MAJOR, RuleResultStatus.PASSED),
        _o("completeness", Severity.MAJOR, RuleResultStatus.FAILED),
    ])
    # passed_weight=2, total_weight=4
    assert r["by_dimension"]["completeness"]["score"] == pytest.approx(50.0)


def test_weighted_by_severity():
    # critical passed (w=3) + minor failed (w=1) → 100 * 3/4 = 75
    r = compute_scores([
        _o("completeness", Severity.CRITICAL, RuleResultStatus.PASSED),
        _o("completeness", Severity.MINOR, RuleResultStatus.FAILED),
    ])
    assert r["by_dimension"]["completeness"]["score"] == pytest.approx(75.0)


# --- ERROR / SKIPPED ---

def test_error_excluded_from_score():
    r = compute_scores([
        _o("completeness", Severity.MAJOR, RuleResultStatus.PASSED),
        _o("completeness", Severity.MAJOR, RuleResultStatus.ERROR),
    ])
    # Seule la PASSED contribue → 100
    assert r["by_dimension"]["completeness"]["score"] == pytest.approx(100.0)
    assert r["by_dimension"]["completeness"]["executable_rules"] == 1
    assert r["by_dimension"]["completeness"]["total_rules"] == 2
    assert r["by_dimension"]["completeness"]["error"] == 1


def test_skipped_excluded_from_score():
    r = compute_scores([
        _o("completeness", Severity.MAJOR, RuleResultStatus.SKIPPED),
        _o("completeness", Severity.MAJOR, RuleResultStatus.FAILED),
    ])
    assert r["by_dimension"]["completeness"]["score"] == pytest.approx(0.0)
    assert r["by_dimension"]["completeness"]["executable_rules"] == 1
    assert r["by_dimension"]["completeness"]["skipped"] == 1


def test_only_error_score_is_none():
    r = compute_scores([
        _o("completeness", Severity.MAJOR, RuleResultStatus.ERROR),
    ])
    assert r["by_dimension"]["completeness"]["score"] is None
    assert r["global_score"] is None


def test_empty_outcomes_no_score():
    r = compute_scores([])
    assert r["global_score"] is None
    assert r["by_dimension"] == {}


# --- Global pondéré par nombre de règles exécutables ---

def test_global_weighted_by_executable_count():
    # validity : 1 passed + 1 failed (major), score 50, exec 2
    # completeness : 1 passed (critical), score 100, exec 1
    # global = (50*2 + 100*1) / (2+1) = 200/3
    r = compute_scores([
        _o("validity", Severity.MAJOR, RuleResultStatus.PASSED),
        _o("validity", Severity.MAJOR, RuleResultStatus.FAILED),
        _o("completeness", Severity.CRITICAL, RuleResultStatus.PASSED),
    ])
    assert r["by_dimension"]["validity"]["score"] == pytest.approx(50.0)
    assert r["by_dimension"]["completeness"]["score"] == pytest.approx(100.0)
    assert r["global_score"] == pytest.approx(200 / 3)


def test_dimension_with_no_executable_excluded_from_global():
    # validity : 1 passed → 100 (exec 1)
    # completeness : 1 error → None (exec 0) → exclue
    r = compute_scores([
        _o("validity", Severity.MAJOR, RuleResultStatus.PASSED),
        _o("completeness", Severity.MAJOR, RuleResultStatus.ERROR),
    ])
    assert r["global_score"] == pytest.approx(100.0)
    assert r["by_dimension"]["completeness"]["score"] is None


def test_multiple_dimensions_none():
    r = compute_scores([
        _o("completeness", Severity.MAJOR, RuleResultStatus.ERROR),
        _o("validity", Severity.MAJOR, RuleResultStatus.SKIPPED),
    ])
    assert r["global_score"] is None
    assert r["by_dimension"]["completeness"]["score"] is None
    assert r["by_dimension"]["validity"]["score"] is None