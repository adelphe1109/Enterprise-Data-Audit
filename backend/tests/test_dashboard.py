from uuid import uuid4

import pandas as pd
import pytest

from app.core.exceptions import AuditError
from app.infrastructure.db.models.enums import (
    AuditStatus, DataSourceType, Severity,
)
from app.infrastructure.db.models.source import DataSource, Dataset
from app.services.audit_service import AuditService
from app.services.dashboard_service import DashboardService
from app.services.rule_service import RuleService


def _seed(db_session, tmp_path, df, name):
    p = tmp_path / name
    df.to_parquet(p, index=False)
    src = DataSource(
        name=f"src_{name}", source_type=DataSourceType.CSV, config={},
    )
    db_session.add(src)
    db_session.flush()
    ds = Dataset(
        data_source_id=src.id, name=f"ds_{name}",
        storage_path=str(p), snapshot_hash="a" * 64,
        row_count=len(df), column_count=len(df.columns),
        extra_metadata={},
    )
    db_session.add(ds)
    db_session.flush()
    return ds


# --- Overview ---

def test_overview_empty(db_session):
    o = DashboardService(db_session).overview()
    assert o["total_datasets"] == 0
    assert o["datasets_with_audit"] == 0
    assert o["total_audits"] == 0
    assert o["global_score"] is None
    assert o["by_dimension"] == {}
    assert o["total_rules"] == 0


def test_overview_with_one_audit(db_session, tmp_path):
    ds = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2, 3]}), "one.parquet")
    RuleService(db_session).create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    AuditService(db_session).create_and_execute(ds.id)

    o = DashboardService(db_session).overview()
    assert o["total_datasets"] == 1
    assert o["datasets_with_audit"] == 1
    assert o["total_audits"] == 1
    assert o["global_score"] == pytest.approx(100.0)
    assert o["coverage_rate"] == pytest.approx(1.0)
    assert o["total_rules"] == 1
    assert o["passed_rules"] == 1
    assert o["failed_rules"] == 0
    assert o["by_dimension"]["completeness"]["score"] == pytest.approx(100.0)


def test_overview_uses_latest_audit_only(db_session, tmp_path):
    """Deux audits sur le même dataset → l'overview utilise le dernier."""
    ds = _seed(
        db_session, tmp_path,
        pd.DataFrame({"a": [1, None, 3]}), "twice.parquet",
    )
    rs = RuleService(db_session)
    r, _ = rs.create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    svc = AuditService(db_session)
    svc.create_and_execute(ds.id)  # FAILED
    rs.update_rule(r.id, is_active=False)
    svc.create_and_execute(ds.id)  # completed, 0 règle → score None

    o = DashboardService(db_session).overview()
    assert o["total_audits"] == 2
    assert o["global_score"] is None  # dernier audit = 0 règle


def test_overview_multi_dataset_aggregates(db_session, tmp_path):
    ds1 = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2, 3]}), "d1.parquet")
    ds2 = _seed(db_session, tmp_path, pd.DataFrame({"b": [None, "x", "y"]}), "d2.parquet")

    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds1.id, name="r1", description=None,
        rule_type="completeness.not_null", severity=Severity.CRITICAL,
        params={"column": "a"},
    )
    rs.create_rule(
        dataset_id=ds2.id, name="r2", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "b"},
    )
    svc = AuditService(db_session)
    svc.create_and_execute(ds1.id)
    svc.create_and_execute(ds2.id)

    o = DashboardService(db_session).overview()
    # completeness : passed_weight=3 (critical), total_weight=3+2=5 → 60
    assert o["by_dimension"]["completeness"]["score"] == pytest.approx(60.0)
    assert o["total_anomalies_detected"] == 1
    assert o["anomalies_by_severity"]["major"] == 1


# --- Ranking ---

def test_ranking_empty(db_session):
    assert DashboardService(db_session).ranking() == []


def test_ranking_worst_first(db_session, tmp_path):
    ds1 = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2, 3]}), "good.parquet")
    ds2 = _seed(db_session, tmp_path, pd.DataFrame({"b": [None, None, None]}), "bad.parquet")

    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds1.id, name="r1", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    rs.create_rule(
        dataset_id=ds2.id, name="r2", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "b"},
    )
    svc = AuditService(db_session)
    svc.create_and_execute(ds1.id)
    svc.create_and_execute(ds2.id)

    ranking = DashboardService(db_session).ranking()
    assert len(ranking) == 2
    assert ranking[0]["global_score"] == pytest.approx(0.0)
    assert ranking[1]["global_score"] == pytest.approx(100.0)


# --- Evolution ---

def test_evolution_multiple_audits(db_session, tmp_path):
    ds = _seed(
        db_session, tmp_path,
        pd.DataFrame({"a": [None, None, 3]}), "ev.parquet",
    )
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    svc = AuditService(db_session)
    svc.create_and_execute(ds.id)
    svc.create_and_execute(ds.id)

    evo = DashboardService(db_session).evolution(ds.id)
    assert len(evo) == 2
    assert evo[0]["created_at"] <= evo[1]["created_at"]
    assert evo[0]["global_score"] == pytest.approx(0.0)


def test_evolution_unknown_dataset(db_session):
    with pytest.raises(AuditError):
        DashboardService(db_session).evolution(uuid4())


# --- Compare ---

def test_compare_audits_same_dataset(db_session, tmp_path):
    ds = _seed(
        db_session, tmp_path,
        pd.DataFrame({"a": [None, 2, 3]}), "cmp.parquet",
    )
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="r1", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    svc = AuditService(db_session)
    a1 = svc.create_and_execute(ds.id)  # FAILED → 0

    rs.create_rule(
        dataset_id=ds.id, name="r2", description=None,
        rule_type="uniqueness.unique", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    a2 = svc.create_and_execute(ds.id)  # 1 fail + 1 pass → 50

    cmp = DashboardService(db_session).compare_audits(a1.id, a2.id)
    assert cmp["delta_global_score"] == pytest.approx(50.0)
    diffs_by_name = {d["rule_name"]: d for d in cmp["rule_diffs"]}
    assert diffs_by_name["r2"]["change"] == "added"
    assert diffs_by_name["r1"]["change"] == "unchanged"


def test_compare_detects_removed_rule(db_session, tmp_path):
    ds = _seed(
        db_session, tmp_path,
        pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}), "rem.parquet",
    )
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="r1", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    r2, _ = rs.create_rule(
        dataset_id=ds.id, name="r2", description=None,
        rule_type="completeness.not_null", severity=Severity.MINOR,
        params={"column": "b"},
    )
    svc = AuditService(db_session)
    a1 = svc.create_and_execute(ds.id)
    rs.update_rule(r2.id, is_active=False)
    a2 = svc.create_and_execute(ds.id)

    cmp = DashboardService(db_session).compare_audits(a1.id, a2.id)
    diffs_by_name = {d["rule_name"]: d for d in cmp["rule_diffs"]}
    assert diffs_by_name["r2"]["change"] == "removed"


def test_compare_rejects_different_datasets(db_session, tmp_path):
    ds1 = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2]}), "d1.parquet")
    ds2 = _seed(db_session, tmp_path, pd.DataFrame({"b": [3, 4]}), "d2.parquet")
    svc = AuditService(db_session)
    a1 = svc.create_and_execute(ds1.id)
    a2 = svc.create_and_execute(ds2.id)
    with pytest.raises(AuditError):
        DashboardService(db_session).compare_audits(a1.id, a2.id)


# --- API endpoints ---

def test_api_overview(client, db_session, tmp_path):
    ds = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2, 3]}), "api.parquet")
    RuleService(db_session).create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    AuditService(db_session).create_and_execute(ds.id)
    resp = client.get("/api/dashboard/overview")
    assert resp.status_code == 200
    assert resp.json()["total_datasets"] == 1
    assert resp.json()["global_score"] == pytest.approx(100.0)


def test_api_ranking(client, db_session, tmp_path):
    ds = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2, 3]}), "rk.parquet")
    RuleService(db_session).create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    AuditService(db_session).create_and_execute(ds.id)
    resp = client.get("/api/dashboard/ranking?limit=5")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_api_evolution(client, db_session, tmp_path):
    ds = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2, 3]}), "evapi.parquet")
    RuleService(db_session).create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    AuditService(db_session).create_and_execute(ds.id)
    resp = client.get(f"/api/dashboard/evolution/{ds.id}")
    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_api_evolution_unknown(client):
    resp = client.get(f"/api/dashboard/evolution/{uuid4()}")
    assert resp.status_code == 404


def test_api_compare(client, db_session, tmp_path):
    ds = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2, 3]}), "cmpapi.parquet")
    RuleService(db_session).create_rule(
        dataset_id=ds.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    svc = AuditService(db_session)
    a1 = svc.create_and_execute(ds.id)
    a2 = svc.create_and_execute(ds.id)
    resp = client.get(f"/api/dashboard/compare/{a1.id}/{a2.id}")
    assert resp.status_code == 200
    assert resp.json()["delta_global_score"] == pytest.approx(0.0)