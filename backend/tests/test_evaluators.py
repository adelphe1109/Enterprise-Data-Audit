from pathlib import Path
from uuid import uuid4
import pandas as pd
import pytest

from app.domain.rules.evaluators import EVALUATORS
from app.infrastructure.db.models.enums import RuleResultStatus


def _p(tmp_path, df, name="d.parquet") -> Path:
    p = tmp_path / name
    df.to_parquet(p, index=False)
    return p


# --- completeness.not_null ---

def test_not_null_passes(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"a": ["x", "y", "z"]}))
    r = EVALUATORS["completeness.not_null"].evaluate(p, {"column": "a"})
    assert r.status == RuleResultStatus.PASSED
    assert r.rows_checked == 3
    assert r.rows_failed == 0
    assert r.anomalies == []


def test_not_null_fails(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"a": ["x", None, "z", None]}))
    r = EVALUATORS["completeness.not_null"].evaluate(p, {"column": "a"})
    assert r.status == RuleResultStatus.FAILED
    assert r.rows_checked == 4
    assert r.rows_failed == 2
    assert [a["row_index"] for a in r.anomalies] == [1, 3]
    assert r.failure_rate == pytest.approx(0.5)


def test_not_null_sample_limit(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"a": [None] * 100}))
    r = EVALUATORS["completeness.not_null"].evaluate(
        p, {"column": "a"}, sample_limit=10,
    )
    assert r.rows_failed == 100
    assert len(r.anomalies) == 10


# --- completeness.not_empty ---

def test_not_empty_whitespace_fails(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"a": ["ok", "", "  ", None, "fine"]}))
    r = EVALUATORS["completeness.not_empty"].evaluate(p, {"column": "a"})
    assert r.status == RuleResultStatus.FAILED
    assert r.rows_failed == 3


# --- uniqueness.unique ---

def test_unique_passes(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"id": [1, 2, 3, 4]}))
    r = EVALUATORS["uniqueness.unique"].evaluate(p, {"column": "id"})
    assert r.status == RuleResultStatus.PASSED
    assert r.rows_checked == 4
    assert r.rows_failed == 0


def test_unique_fails_counts_all_occurrences(tmp_path):
    # 1 apparaît 3x, 2 apparaît 2x → 5 rows failed
    p = _p(tmp_path, pd.DataFrame({"id": [1, 1, 2, 2, 1, 3]}))
    r = EVALUATORS["uniqueness.unique"].evaluate(p, {"column": "id"})
    assert r.status == RuleResultStatus.FAILED
    assert r.rows_checked == 6
    assert r.rows_failed == 5
    assert r.details["duplicate_value_count"] == 2


def test_unique_ignores_nulls(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"id": [1, 2, None, None]}))
    r = EVALUATORS["uniqueness.unique"].evaluate(p, {"column": "id"})
    assert r.status == RuleResultStatus.PASSED
    assert r.rows_checked == 2  # non-nulls


# --- validity.regex ---

def test_regex_fails(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"e": ["a@b.com", "not-email", "c@d.com"]}))
    r = EVALUATORS["validity.regex"].evaluate(
        p, {"column": "e", "pattern": r"^[^@]+@[^@]+\.[a-z]{2,}$"},
    )
    assert r.status == RuleResultStatus.FAILED
    assert r.rows_checked == 3
    assert r.rows_failed == 1
    assert r.anomalies[0]["detected_value"] == "not-email"


def test_regex_skips_nulls(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"e": ["a@b.com", None, "c@d.com"]}))
    r = EVALUATORS["validity.regex"].evaluate(
        p, {"column": "e", "pattern": r"^.+@.+\..+$"},
    )
    assert r.rows_checked == 2  # NULLs skippés
    assert r.rows_failed == 0


# --- validity.range ---

def test_range_inclusive(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"v": [0.0, 5.0, 10.0, 15.0]}))
    r = EVALUATORS["validity.range"].evaluate(
        p, {"column": "v", "min": 0, "max": 10, "inclusive": True},
    )
    assert r.rows_failed == 1  # 15 > 10
    assert r.rows_checked == 4


def test_range_exclusive(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"v": [0.0, 5.0, 10.0]}))
    r = EVALUATORS["validity.range"].evaluate(
        p, {"column": "v", "min": 0, "max": 10, "inclusive": False},
    )
    assert r.rows_failed == 2  # 0 et 10 exclus


def test_range_skips_non_castable(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"v": ["1.0", "5.0", "not_a_number"]}))
    r = EVALUATORS["validity.range"].evaluate(
        p, {"column": "v", "min": 0, "max": 10},
    )
    assert r.rows_checked == 2  # non-castable skippé
    assert r.rows_failed == 0
    assert r.details["cast_failures"] == 1


# --- validity.in_set ---

def test_in_set_fails(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"s": ["A", "B", "C", "D"]}))
    r = EVALUATORS["validity.in_set"].evaluate(
        p, {"column": "s", "values": ["A", "B", "C"]},
    )
    assert r.rows_failed == 1
    assert r.anomalies[0]["detected_value"] == "D"


# --- consistency.comparison ---

def test_comparison_ttc_ge_ht(tmp_path):
    df = pd.DataFrame({"ht": [100.0, 200.0, 50.0], "ttc": [120.0, 180.0, 60.0]})
    p = _p(tmp_path, df)
    r = EVALUATORS["consistency.comparison"].evaluate(
        p, {"left_column": "ttc", "right_column": "ht", "operator": ">="},
    )
    assert r.rows_failed == 1  # 180 < 200
    assert r.anomalies[0]["row_index"] == 1
    assert r.anomalies[0]["detected_value"] == "180.0"


def test_comparison_with_tolerance(tmp_path):
    df = pd.DataFrame({"a": [100.0, 100.01], "b": [100.0, 100.0]})
    p = _p(tmp_path, df)
    r = EVALUATORS["consistency.comparison"].evaluate(
        p, {"left_column": "a", "right_column": "b",
            "operator": "==", "tolerance": 0.05},
    )
    assert r.rows_failed == 0  # 0.01 < 0.05 tolérance


def test_comparison_skips_null_rows(tmp_path):
    df = pd.DataFrame({"a": [100.0, None, 50.0], "b": [90.0, 90.0, None]})
    p = _p(tmp_path, df)
    r = EVALUATORS["consistency.comparison"].evaluate(
        p, {"left_column": "a", "right_column": "b", "operator": ">="},
    )
    assert r.rows_checked == 1  # seule la ligne 0 a les deux valeurs
    assert r.rows_failed == 0


# --- consistency.date_order ---

def test_date_order_allow_equal(tmp_path):
    df = pd.DataFrame({
        "d1": ["2024-01-01", "2024-01-01", "2024-02-01"],
        "d2": ["2024-01-01", "2024-01-15", "2024-01-15"],
    })
    p = _p(tmp_path, df)
    r = EVALUATORS["consistency.date_order"].evaluate(
        p, {"earlier_column": "d1", "later_column": "d2", "allow_equal": True},
    )
    assert r.rows_failed == 1  # ligne 2 : 2024-02-01 > 2024-01-15


def test_date_order_strict(tmp_path):
    df = pd.DataFrame({
        "d1": ["2024-01-01", "2024-01-01"],
        "d2": ["2024-01-01", "2024-02-01"],
    })
    p = _p(tmp_path, df)
    r = EVALUATORS["consistency.date_order"].evaluate(
        p, {"earlier_column": "d1", "later_column": "d2", "allow_equal": False},
    )
    assert r.rows_failed == 1  # ligne 0 : égalité interdite


# --- consistency.conditional_required ---

def test_conditional_required(tmp_path):
    df = pd.DataFrame({
        "status": ["shipped", "pending", "shipped", "pending"],
        "shipped_at": ["2024-01-01", None, None, None],
    })
    p = _p(tmp_path, df)
    r = EVALUATORS["consistency.conditional_required"].evaluate(
        p, {"condition_column": "status", "condition_value": "shipped",
            "required_column": "shipped_at"},
    )
    assert r.rows_checked == 2  # 2 lignes "shipped"
    assert r.rows_failed == 1  # ligne 2 shipped_at=NULL


# --- Error handling ---

def test_evaluator_returns_error_on_missing_column(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"a": [1, 2, 3]}))
    r = EVALUATORS["completeness.not_null"].evaluate(p, {"column": "missing"})
    assert r.status == RuleResultStatus.ERROR
    assert "missing" in r.details["error"]


def test_evaluator_returns_error_on_invalid_regex(tmp_path):
    p = _p(tmp_path, pd.DataFrame({"s": ["abc"]}))
    r = EVALUATORS["validity.regex"].evaluate(
        p, {"column": "s", "pattern": "[unclosed"},
    )
    assert r.status == RuleResultStatus.ERROR


# --- Registry completeness ---

def test_registry_covers_all_rule_types():
    from app.domain.rules.registry import RULE_TYPES
    assert set(EVALUATORS.keys()) == set(RULE_TYPES.keys())

def test_referential_passes(tmp_path):
    source = tmp_path / "src.parquet"
    ref = tmp_path / "ref.parquet"
    pd.DataFrame({"cid": ["C1", "C2", "C3"]}).to_parquet(source, index=False)
    pd.DataFrame({"id": ["C1", "C2", "C3", "C4"]}).to_parquet(ref, index=False)
    r = EVALUATORS["referential_integrity.foreign_key_exists"].evaluate(
        source,
        {"column": "cid", "reference_dataset_id": str(uuid4()),
         "reference_column": "id"},
        context={"reference_parquet_path": str(ref)},
    )
    assert r.status == RuleResultStatus.PASSED
    assert r.rows_checked == 3
    assert r.rows_failed == 0


def test_referential_fails(tmp_path):
    source = tmp_path / "src.parquet"
    ref = tmp_path / "ref.parquet"
    pd.DataFrame({"cid": ["C1", "C2", "C9"]}).to_parquet(source, index=False)
    pd.DataFrame({"id": ["C1", "C2", "C3"]}).to_parquet(ref, index=False)
    r = EVALUATORS["referential_integrity.foreign_key_exists"].evaluate(
        source,
        {"column": "cid", "reference_dataset_id": str(uuid4()),
         "reference_column": "id"},
        context={"reference_parquet_path": str(ref)},
    )
    assert r.status == RuleResultStatus.FAILED
    assert r.rows_failed == 1
    assert r.anomalies[0]["detected_value"] == "C9"


def test_referential_skips_nulls(tmp_path):
    source = tmp_path / "src.parquet"
    ref = tmp_path / "ref.parquet"
    pd.DataFrame({"cid": ["C1", None, "C2"]}).to_parquet(source, index=False)
    pd.DataFrame({"id": ["C1", "C2"]}).to_parquet(ref, index=False)
    r = EVALUATORS["referential_integrity.foreign_key_exists"].evaluate(
        source,
        {"column": "cid", "reference_dataset_id": str(uuid4()),
         "reference_column": "id"},
        context={"reference_parquet_path": str(ref)},
    )
    assert r.rows_checked == 2  # NULL skippé
    assert r.rows_failed == 0


def test_referential_error_when_context_missing(tmp_path):
    source = tmp_path / "src.parquet"
    pd.DataFrame({"cid": ["C1"]}).to_parquet(source, index=False)
    r = EVALUATORS["referential_integrity.foreign_key_exists"].evaluate(
        source,
        {"column": "cid", "reference_dataset_id": str(uuid4()),
         "reference_column": "id"},
        context=None,
    )
    assert r.status == RuleResultStatus.ERROR
    assert "reference_parquet_path" in r.details["error"]


def test_referential_error_when_reference_column_missing(tmp_path):
    source = tmp_path / "src.parquet"
    ref = tmp_path / "ref.parquet"
    pd.DataFrame({"cid": ["C1"]}).to_parquet(source, index=False)
    pd.DataFrame({"other": ["C1"]}).to_parquet(ref, index=False)
    r = EVALUATORS["referential_integrity.foreign_key_exists"].evaluate(
        source,
        {"column": "cid", "reference_dataset_id": str(uuid4()),
         "reference_column": "id"},
        context={"reference_parquet_path": str(ref)},
    )
    assert r.status == RuleResultStatus.ERROR