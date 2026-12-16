import pandas as pd
import pytest

from app.core.exceptions import AuditError
from app.domain.rules.registry import RULE_TYPES
from app.infrastructure.db.models.enums import DataSourceType, Severity
from app.infrastructure.db.models.source import DataSource, Dataset
from app.services.rule_service import RuleService


@pytest.fixture
def seeded_dataset(db_session, tmp_path):
    df = pd.DataFrame({
        "id": [1, 2, 3],
        "email": ["a@b.com", "c@d.com", "e@f.com"],
        "montant": [10.0, 20.0, 30.0],
    })
    p = tmp_path / "d.parquet"
    df.to_parquet(p, index=False)
    src = DataSource(name="src", source_type=DataSourceType.CSV, config={})
    db_session.add(src)
    db_session.flush()
    ds = Dataset(
        data_source_id=src.id, name="ds", storage_path=str(p),
        snapshot_hash="a" * 64, row_count=3, column_count=3,
        extra_metadata={},
    )
    db_session.add(ds)
    db_session.flush()
    return ds


# --- Création ---

def test_create_rule_creates_version_1(db_session, seeded_dataset):
    svc = RuleService(db_session)
    rule, version = svc.create_rule(
        dataset_id=seeded_dataset.id,
        name="Email obligatoire",
        description=None,
        rule_type="completeness.not_null",
        severity=Severity.MAJOR,
        params={"column": "email"},
    )
    assert rule.id is not None
    assert version.version == 1
    assert version.params == {"column": "email"}
    assert rule.dimension.value == "completeness"


def test_create_rule_rejects_unknown_rule_type(db_session, seeded_dataset):
    svc = RuleService(db_session)
    with pytest.raises(AuditError):
        svc.create_rule(
            dataset_id=seeded_dataset.id, name="x", description=None,
            rule_type="does.not.exist", severity=Severity.MINOR,
            params={"column": "email"},
        )


def test_create_rule_rejects_missing_column(db_session, seeded_dataset):
    svc = RuleService(db_session)
    with pytest.raises(AuditError) as exc:
        svc.create_rule(
            dataset_id=seeded_dataset.id, name="x", description=None,
            rule_type="completeness.not_null", severity=Severity.MINOR,
            params={"column": "colonne_qui_nexiste_pas"},
        )
    assert "Colonnes inconnues" in str(exc.value)


def test_create_rule_rejects_invalid_params(db_session, seeded_dataset):
    svc = RuleService(db_session)
    with pytest.raises(AuditError):
        svc.create_rule(
            dataset_id=seeded_dataset.id, name="x", description=None,
            rule_type="validity.range", severity=Severity.MINOR,
            params={"column": "montant", "min": "pas_un_nombre"},
        )


def test_create_rule_multi_column_checks_both(db_session, seeded_dataset):
    svc = RuleService(db_session)
    # comparison exige left_column + right_column. Ici right_column est inconnue.
    with pytest.raises(AuditError):
        svc.create_rule(
            dataset_id=seeded_dataset.id, name="x", description=None,
            rule_type="consistency.comparison", severity=Severity.MAJOR,
            params={"left_column": "montant", "right_column": "absent",
                    "operator": ">="},
        )


# --- Versioning ---

def test_update_params_creates_new_version(db_session, seeded_dataset):
    svc = RuleService(db_session)
    rule, v1 = svc.create_rule(
        dataset_id=seeded_dataset.id, name="r", description=None,
        rule_type="validity.range", severity=Severity.MAJOR,
        params={"column": "montant", "min": 0, "max": 100},
    )
    rule2, v2 = svc.update_rule(
        rule.id, params={"column": "montant", "min": 0, "max": 200},
        change_reason="seuil augmenté",
    )
    assert v2.version == 2
    assert v2.params["max"] == 200
    assert v2.change_reason == "seuil augmenté"
    versions = svc.list_versions(rule.id)
    assert len(versions) == 2


def test_update_params_identical_no_new_version(db_session, seeded_dataset):
    svc = RuleService(db_session)
    rule, v1 = svc.create_rule(
        dataset_id=seeded_dataset.id, name="r", description=None,
        rule_type="validity.range", severity=Severity.MAJOR,
        params={"column": "montant", "min": 0, "max": 100},
    )
    _, v2 = svc.update_rule(
        rule.id, params={"column": "montant", "min": 0, "max": 100},
    )
    assert v2.version == 1  # inchangée


def test_update_metadata_only_no_new_version(db_session, seeded_dataset):
    svc = RuleService(db_session)
    rule, v1 = svc.create_rule(
        dataset_id=seeded_dataset.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MINOR,
        params={"column": "email"},
    )
    _, v2 = svc.update_rule(
        rule.id, name="nouveau nom", severity=Severity.CRITICAL,
    )
    assert v2.version == 1  # inchangée


# --- Listing ---

def test_list_rules_for_dataset(db_session, seeded_dataset):
    svc = RuleService(db_session)
    svc.create_rule(
        dataset_id=seeded_dataset.id, name="r1", description=None,
        rule_type="completeness.not_null", severity=Severity.MINOR,
        params={"column": "email"},
    )
    svc.create_rule(
        dataset_id=seeded_dataset.id, name="r2", description=None,
        rule_type="uniqueness.unique", severity=Severity.MAJOR,
        params={"column": "id"},
    )
    pairs = svc.list_rules_for_dataset(seeded_dataset.id)
    assert len(pairs) == 2
    assert all(vnum == 1 for _, vnum in pairs)


# --- Registre ---

def test_registry_has_all_expected_types():
    expected = {
        "completeness.not_null",
        "completeness.not_empty",
        "uniqueness.unique",
        "validity.regex",
        "validity.range",
        "validity.in_set",
        "consistency.comparison",
        "consistency.date_order",
        "consistency.conditional_required",
        "referential_integrity.foreign_key_exists",
    }
    assert set(RULE_TYPES.keys()) == expected


# --- Suppression ---

def test_delete_rule_cascades_versions(db_session, seeded_dataset):
    svc = RuleService(db_session)
    rule, _ = svc.create_rule(
        dataset_id=seeded_dataset.id, name="r", description=None,
        rule_type="completeness.not_null", severity=Severity.MINOR,
        params={"column": "email"},
    )
    svc.delete_rule(rule.id)
    with pytest.raises(AuditError):
        svc.get_rule_with_current_version(rule.id)
    # Les versions doivent avoir disparu (cascade)
    from app.infrastructure.db.models.rules import RuleVersion
    count = db_session.query(RuleVersion).filter(
        RuleVersion.rule_id == rule.id
    ).count()
    assert count == 0