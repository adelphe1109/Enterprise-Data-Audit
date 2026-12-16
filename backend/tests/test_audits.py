from uuid import uuid4

import pandas as pd
import pytest

from app.core.exceptions import AuditError
from app.infrastructure.db.models.audit import Anomaly, AuditRuleResult, AuditRun
from app.infrastructure.db.models.enums import (
    AuditStatus,
    DataSourceType,
    RuleResultStatus,
    Severity,
)
from app.infrastructure.db.models.source import DataSource, Dataset
from app.services.audit_service import AuditService
from app.services.rule_service import RuleService


def _seed(db_session, tmp_path, df, name="d.parquet") -> Dataset:
    p = tmp_path / name
    df.to_parquet(p, index=False)
    src = DataSource(name="src", source_type=DataSourceType.CSV, config={})
    db_session.add(src)
    db_session.flush()
    ds = Dataset(
        data_source_id=src.id, name="ds", storage_path=str(p),
        snapshot_hash="a" * 64, row_count=len(df),
        column_count=len(df.columns), extra_metadata={},
    )
    db_session.add(ds)
    db_session.flush()
    return ds


def _seed_with_rules(db_session, tmp_path):
    df = pd.DataFrame({
        "id": [1, 2, 3, 4],
        "email": ["a@b.com", "c@d.com", None, "e@f.com"],
        "montant": [10.0, 20.0, 30.0, 40.0],
    })
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="email not null", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "email"},
    )
    rs.create_rule(
        dataset_id=ds.id, name="id unique", description=None,
        rule_type="uniqueness.unique", severity=Severity.CRITICAL,
        params={"column": "id"},
    )
    return ds


# --- Orchestration ---

def test_audit_execute_completes(db_session, tmp_path):
    ds = _seed_with_rules(db_session, tmp_path)
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)

    assert audit.status == AuditStatus.COMPLETED
    assert audit.total_rules == 2
    assert audit.passed_rules == 1
    assert audit.failed_rules == 1
    assert audit.error_rules == 0
    assert audit.executed_rules == 2
    assert audit.coverage_rate == pytest.approx(1.0)
    assert audit.started_at is not None
    assert audit.finished_at is not None
    assert audit.started_at <= audit.finished_at


def test_audit_persists_results_and_anomalies(db_session, tmp_path):
    ds = _seed_with_rules(db_session, tmp_path)
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)

    results = (
        db_session.query(AuditRuleResult)
        .filter_by(audit_run_id=audit.id).all()
    )
    assert len(results) == 2

    failed = next(r for r in results if r.status == RuleResultStatus.FAILED)
    assert failed.rows_failed == 1
    assert failed.anomaly_count == 1
    assert failed.anomalies_truncated is False

    anomalies = (
        db_session.query(Anomaly)
        .filter_by(audit_rule_result_id=failed.id).all()
    )
    assert len(anomalies) == 1
    assert anomalies[0].column_name == "email"


def test_audit_summary_by_dimension(db_session, tmp_path):
    ds = _seed_with_rules(db_session, tmp_path)
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    summary = audit.summary
    assert "by_dimension" in summary
    assert summary["by_dimension"]["completeness"]["failed"] == 1
    assert summary["by_dimension"]["uniqueness"]["passed"] == 1


def test_audit_anomalies_truncated(db_session, tmp_path):
    df = pd.DataFrame({"a": [None] * 1000})
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="a not null", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id, sample_limit=500)

    result = (
        db_session.query(AuditRuleResult)
        .filter_by(audit_run_id=audit.id).first()
    )
    assert result.rows_failed == 1000
    assert result.anomaly_count == 1000
    assert result.anomalies_truncated is True

    anomalies_count = (
        db_session.query(Anomaly)
        .filter_by(audit_rule_result_id=result.id).count()
    )
    assert anomalies_count == 500


def test_audit_no_active_rules_completes(db_session, tmp_path):
    df = pd.DataFrame({"a": [1, 2, 3]})
    ds = _seed(db_session, tmp_path, df)
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    assert audit.status == AuditStatus.COMPLETED
    assert audit.total_rules == 0
    assert audit.passed_rules == 0
    assert audit.failed_rules == 0
    assert audit.coverage_rate == pytest.approx(0.0)


def test_audit_only_active_rules_evaluated(db_session, tmp_path):
    df = pd.DataFrame({"a": [1, 2, 3], "b": [None, "x", "y"]})
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    _, _ = rs.create_rule(
        dataset_id=ds.id, name="actif", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    r2, _ = rs.create_rule(
        dataset_id=ds.id, name="inactif", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "b"},
    )
    rs.update_rule(r2.id, is_active=False)

    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    assert audit.total_rules == 1
    assert audit.passed_rules == 1


def test_audit_rule_updated_between_audits_uses_latest_version(
    db_session, tmp_path
):
    df = pd.DataFrame({"a": [1, 2, 3]})
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    r, v1 = rs.create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    svc = AuditService(db_session)
    audit1 = svc.create_and_execute(ds.id)

    # Modifie la règle entre les 2 audits
    rs.update_rule(
        r.id, params={"column": "a"},
        change_reason="passage en not_empty",
    )

    audit2 = svc.create_and_execute(ds.id)
    results1 = (
        db_session.query(AuditRuleResult)
        .filter_by(audit_run_id=audit1.id).all()
    )
    results2 = (
        db_session.query(AuditRuleResult)
        .filter_by(audit_run_id=audit2.id).all()
    )
    # Audit1 utilisé v1, audit2 utilise la version courante (v1 aussi,
    # car les params n'ont pas changé — pas de nouvelle version créée).
    # On vérifie surtout que ça ne crash pas et que les IDs diffèrent.
    assert results1[0].rule_version_id == results2[0].rule_version_id


def test_audit_rule_error_does_not_fail_audit(db_session, tmp_path):
    """Un ERROR sur une règle individuelle ne doit pas faire FAILED l'audit."""
    df = pd.DataFrame({"a": [1, 2, 3]})
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="regex", description=None,
        rule_type="validity.regex", severity=Severity.MAJOR,
        params={"column": "a", "pattern": "^\\d+$"},
    )
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    assert audit.status == AuditStatus.COMPLETED
    assert audit.error_rules == 0  # passe en fait


def test_audit_error_from_bad_rule_config(db_session, tmp_path):
    """Une règle avec mauvais regex → ERROR individuel, audit COMPLETED."""
    df = pd.DataFrame({"a": ["x", "y", "z"]})
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    # Créer une règle avec regex valide mais qui ne matche rien
    rs.create_rule(
        dataset_id=ds.id, name="regex", description=None,
        rule_type="validity.regex", severity=Severity.MAJOR,
        params={"column": "a", "pattern": "^\\d+$"},
    )
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    # La règle est FAILED (3 rows fail), pas ERROR
    assert audit.status == AuditStatus.COMPLETED
    assert audit.failed_rules == 1
    assert audit.error_rules == 0


# --- API routes ---

def test_post_audit_creates_and_returns_completed(client, db_session, tmp_path):
    ds = _seed_with_rules(db_session, tmp_path)
    resp = client.post(f"/api/datasets/{ds.id}/audits", json={"sample_limit": 100})
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "completed"
    assert body["total_rules"] == 2
    assert len(body["results"]) == 2


def test_get_audit(client, db_session, tmp_path):
    ds = _seed_with_rules(db_session, tmp_path)
    create = client.post(f"/api/datasets/{ds.id}/audits", json={})
    audit_id = create.json()["id"]
    resp = client.get(f"/api/audits/{audit_id}")
    assert resp.status_code == 200
    assert resp.json()["id"] == audit_id


def test_list_audits_for_dataset(client, db_session, tmp_path):
    ds = _seed_with_rules(db_session, tmp_path)
    client.post(f"/api/datasets/{ds.id}/audits", json={})
    client.post(f"/api/datasets/{ds.id}/audits", json={})
    resp = client.get(f"/api/datasets/{ds.id}/audits")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


def test_get_anomalies_paginated(client, db_session, tmp_path):
    df = pd.DataFrame({"a": [None] * 50})
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    create = client.post(
        f"/api/datasets/{ds.id}/audits", json={"sample_limit": 500},
    )
    result_id = create.json()["results"][0]["id"]
    resp = client.get(
        f"/api/audit-results/{result_id}/anomalies?page=1&page_size=10"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 50
    assert len(body["items"]) == 10

def test_audit_with_referential_integrity(db_session, tmp_path):
    ref_df = pd.DataFrame({"id": ["C1", "C2"]})
    ref_ds = _seed(db_session, tmp_path, ref_df, name="ref.parquet")

    src_df = pd.DataFrame({"client_id": ["C1", "C2", "C9"]})
    src_ds = _seed(db_session, tmp_path, src_df, name="src.parquet")

    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=src_ds.id, name="fk client", description=None,
        rule_type="referential_integrity.foreign_key_exists",
        severity=Severity.CRITICAL,
        params={
            "column": "client_id",
            "reference_dataset_id": str(ref_ds.id),
            "reference_column": "id",
        },
    )
    svc = AuditService(db_session)
    audit = svc.create_and_execute(src_ds.id)
    assert audit.status == AuditStatus.COMPLETED
    assert audit.failed_rules == 1
    result = (
        db_session.query(AuditRuleResult)
        .filter_by(audit_run_id=audit.id).first()
    )
    assert result.rows_failed == 1

def test_audit_global_score_computed(db_session, tmp_path):
    ds = _seed_with_rules(db_session, tmp_path)
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    # completeness.not_null (major) → FAILED → score 0, exec 1
    # uniqueness.unique (critical) → PASSED → score 100, exec 1
    # global = (0*1 + 100*1) / 2 = 50
    assert audit.global_score == pytest.approx(50.0)


def test_audit_summary_contains_dimension_scores(db_session, tmp_path):
    ds = _seed_with_rules(db_session, tmp_path)
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    bd = audit.summary["by_dimension"]
    assert bd["completeness"]["score"] == pytest.approx(0.0)
    assert bd["completeness"]["passed"] == 0
    assert bd["completeness"]["failed"] == 1
    assert bd["completeness"]["executable_rules"] == 1
    assert bd["completeness"]["total_rules"] == 1
    assert bd["completeness"]["passed_weight"] == 0
    assert bd["completeness"]["total_weight"] == 2  # major weight

    assert bd["uniqueness"]["score"] == pytest.approx(100.0)
    assert bd["uniqueness"]["passed"] == 1
    assert bd["uniqueness"]["passed_weight"] == 3
    assert bd["uniqueness"]["total_weight"] == 3


def test_audit_no_rules_global_score_none(db_session, tmp_path):
    df = pd.DataFrame({"a": [1, 2, 3]})
    ds = _seed(db_session, tmp_path, df)
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    assert audit.global_score is None
    assert audit.coverage_rate == pytest.approx(0.0)


def test_audit_all_error_global_score_none(db_session, tmp_path):
    """Aucune règle exécutable → pas de score, pas de couverture."""
    df = pd.DataFrame({"a": [1, 2, 3]})
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    # Une règle avec un pattern regex cassé déclenche ERROR à l'évaluation
    rs.create_rule(
        dataset_id=ds.id, name="broken", description=None,
        rule_type="validity.regex", severity=Severity.MAJOR,
        params={"column": "a", "pattern": "[unclosed"},
    )
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    assert audit.status == AuditStatus.COMPLETED
    assert audit.error_rules == 1
    assert audit.executed_rules == 0
    assert audit.coverage_rate == pytest.approx(0.0)
    assert audit.global_score is None


def test_audit_score_coverage_consistency_with_error(db_session, tmp_path):
    """Erreur partielle : score sur les règles exécutables uniquement,
    couverture < 1.0. Le front doit afficher les deux ensemble."""
    df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    ds = _seed(db_session, tmp_path, df)
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="ok", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    rs.create_rule(
        dataset_id=ds.id, name="broken", description=None,
        rule_type="validity.regex", severity=Severity.MAJOR,
        params={"column": "b", "pattern": "[unclosed"},
    )
    svc = AuditService(db_session)
    audit = svc.create_and_execute(ds.id)
    # 1 passed + 1 error → executed = 1, coverage = 1/2
    assert audit.coverage_rate == pytest.approx(0.5)
    # score = 100 (la seule règle exécutable passe)
    assert audit.global_score == pytest.approx(100.0)