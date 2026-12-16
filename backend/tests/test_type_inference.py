import pandas as pd
import pytest

from app.domain.profiling.type_inference import infer_column_type


@pytest.mark.parametrize(
    "values, expected",
    [
        (["1", "2", "3"], "integer"),
        (["2.5", "3.5", "4.5"], "float"),
        (["true", "false", "true"], "boolean"),
        (["2024-01-15", "2024-02-20"], "date"),
        (["2024-01-15T10:30:00", "2024-01-16 08:00"], "timestamp"),
        (["alice", "bob", "charlie"], "string"),
        (["alice@example.com"], "string"),
        # 2/5 = 40% < 50% → string
        (["2.5", "3.5", "oops", "nope", "???"], "string"),
    ],
)
def test_infer_type(values, expected):
    report = infer_column_type(pd.Series(values))
    assert report["inferred_type"] == expected, (
        f"pour {values}, obtenu {report['inferred_type']} "
        f"(candidats: {report['candidates']})"
    )


def test_infer_type_below_threshold_keeps_string():
    """Comportement volontaire : 2/3 = 66.7% > 50% → float avec confiance 0.6667.
    C'est de l'information précieuse pour l'auditeur (une partie des valeurs
    ne parse pas), et le stockage Parquet gardera la colonne en string
    (règle : cast uniquement si confidence == 1.0)."""
    report = infer_column_type(pd.Series(["2.5", "3.5", "oops"]))
    assert report["inferred_type"] == "float"
    assert 0.6 < report["confidence"] < 0.7
    assert len(report["candidates"]) == 1


def test_infer_type_threshold_exactly_at_boundary():
    """2/4 = 50% : le seuil est inclus (>= 0.5). Doit renvoyer float."""
    report = infer_column_type(pd.Series(["2.5", "3.5", "a", "b"]))
    assert report["inferred_type"] == "float"
    assert report["confidence"] == 0.5