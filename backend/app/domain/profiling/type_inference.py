import re
from typing import Any

import pandas as pd

# Regex ancrées. Le `^...$` est important : on exige que la valeur
# ENTIÈRE soit du type, pas juste un préfixe.
_INT_RE = re.compile(r"^[+-]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$"
)

_BOOL_VALUES = {"true", "t", "yes", "y", "1", "false", "f", "no", "n", "0"}

# Ordre de priorité quand deux types ont le même taux de succès.
# integer avant float : '2' match les deux, on préfère integer.
# integer avant boolean : '1' match les deux, on préfère integer.
_TYPE_PRIORITY = {
    "integer": 0,
    "float": 1,
    "boolean": 2,
    "date": 3,
    "timestamp": 4,
}


def infer_column_type(series: pd.Series) -> dict[str, Any]:
    """
    Infère le type d'une colonne à partir de ses valeurs textuelles.

    Contrat :
      - Les valeurs sont comparées telles quelles (pas de cast préalable).
      - `'2.5'` n'est PAS un integer (le `.` échoue au regex entier).
      - `'00123'` EST un integer (les zéros en tête sont acceptés par int()).
      - `'true'`, `'yes'`, `'1'` sont des boolean (parmi d'autres).
      - `'2024-01-15'` est une date ISO ; `'15/01/2024'` est string
        (format non-ISO = donnée suspecte, signalée au profilage J5).
    """
    non_null = series.dropna().astype(str).str.strip()
    total = len(non_null)
    if total == 0:
        return {
            "inferred_type": "string",
            "confidence": 1.0,
            "candidates": [],
            "non_null_count": 0,
            "total_count": int(len(series)),
        }

    lowered = non_null.str.lower()
    bool_mask = lowered.isin(_BOOL_VALUES)

    ok_by_type = {
        "integer": int(non_null.str.match(_INT_RE).sum()),
        "float": int(non_null.str.match(_FLOAT_RE).sum()),
        "boolean": int(bool_mask.sum()),
        "date": int(non_null.str.match(_DATE_RE).sum()),
        "timestamp": int(non_null.str.match(_TIMESTAMP_RE).sum()),
    }

    candidates: list[dict[str, Any]] = []
    for type_name, ok in ok_by_type.items():
        confidence = ok / total
        if confidence >= 0.5:
            candidates.append(
                {
                    "type": type_name,
                    "confidence": round(confidence, 4),
                    "cast_failures": total - ok,
                }
            )

    if not candidates:
        return {
            "inferred_type": "string",
            "confidence": 1.0,
            "candidates": [],
            "non_null_count": total,
            "total_count": int(len(series)),
        }

    candidates.sort(key=lambda c: (-c["confidence"], _TYPE_PRIORITY[c["type"]]))
    best = candidates[0]
    return {
        "inferred_type": best["type"],
        "confidence": best["confidence"],
        "candidates": candidates,
        "non_null_count": total,
        "total_count": int(len(series)),
    }