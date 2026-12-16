import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.models.enums import DataSourceType, Severity
from app.infrastructure.db.models.source import DataSource, Dataset
from app.services.audit_service import AuditService
from app.services.rule_service import RuleService


def _seed(db_session, tmp_path, df, name="d.parquet"):
    p = tmp_path / name
    df.to_parquet(p, index=False)
    src = DataSource(name="s", source_type=DataSourceType.CSV, config={})
    db_session.add(src)
    db_session.flush()
    ds = Dataset(
        data_source_id=src.id, name=f"ds_{name}", storage_path=str(p),
        snapshot_hash="a" * 64, row_count=len(df),
        column_count=len(df.columns), extra_metadata={},
    )
    db_session.add(ds)
    db_session.flush()
    return ds


def test_pdf_report_returns_valid_pdf(client, db_session, tmp_path):
    ds = _seed(
        db_session, tmp_path,
        pd.DataFrame({"a": [1, None, 3], "b": ["x", "y", "z"]}),
    )
    rs = RuleService(db_session)
    rs.create_rule(
        dataset_id=ds.id, name="a not null", description=None,
        rule_type="completeness.not_null", severity=Severity.MAJOR,
        params={"column": "a"},
    )
    audit = AuditService(db_session).create_and_execute(ds.id)
    resp = client.get(f"/api/audits/{audit.id}/report")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert "attachment" in resp.headers["content-disposition"]
    assert resp.content[:5] == b"%PDF-"
    assert len(resp.content) > 1000


def test_pdf_report_404_unknown_audit(client):
    from uuid import uuid4
    resp = client.get(f"/api/audits/{uuid4()}/report")
    assert resp.status_code == 404


def test_pdf_report_no_rules_still_works(client, db_session, tmp_path):
    """Un audit sans règle doit produire un PDF valide (pas 500)."""
    ds = _seed(db_session, tmp_path, pd.DataFrame({"a": [1, 2, 3]}))
    audit = AuditService(db_session).create_and_execute(ds.id)
    resp = client.get(f"/api/audits/{audit.id}/report")
    assert resp.status_code == 200
    assert resp.content[:5] == b"%PDF-"