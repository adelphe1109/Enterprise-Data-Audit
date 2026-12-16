import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import duckdb

from app.domain.rules.result import EvaluationResult
from app.infrastructure.db.models.enums import RuleResultStatus

DEFAULT_SAMPLE_LIMIT = 500
MAX_SAMPLE_LIMIT = 5000
MAX_DETECTED_LEN = 500


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def escape_str(s: str) -> str:
    return s.replace("'", "''")


def truncate(v: Any, max_len: int = MAX_DETECTED_LEN) -> str | None:
    if v is None:
        return None
    s = str(v)
    return s if len(s) <= max_len else s[:max_len] + "..."


class BaseEvaluator(ABC):
    rule_type: str = ""

    @abstractmethod
    def evaluate(
        self,
        parquet_path: Path,
        params: dict[str, Any],
        sample_limit: int = DEFAULT_SAMPLE_LIMIT,
        context: dict[str, Any] | None = None,
    ) -> EvaluationResult:
        ...


class SqlEvaluator(BaseEvaluator):
    """Évaluateur SQL DuckDB. Gère timing, format de retour, exceptions."""

    def evaluate(self, parquet_path, params, sample_limit=DEFAULT_SAMPLE_LIMIT, context=None):
        t0 = time.perf_counter()
        sample_limit = min(max(1, sample_limit), MAX_SAMPLE_LIMIT)

        if not parquet_path.exists():
            return EvaluationResult(
                status=RuleResultStatus.ERROR,
                rows_checked=0, rows_failed=0, duration_ms=0,
                details={"error": f"Parquet introuvable : {parquet_path}"},
            )

        con = duckdb.connect()
        try:
            escaped = escape_str(str(parquet_path))
            result = self._run(con, escaped, params, sample_limit, context=context)
            status = (
                RuleResultStatus.PASSED if result["rows_failed"] == 0
                else RuleResultStatus.FAILED
            )
            return EvaluationResult(
                status=status,
                rows_checked=int(result["rows_checked"]),
                rows_failed=int(result["rows_failed"]),
                duration_ms=int((time.perf_counter() - t0) * 1000),
                details=result.get("details", {}),
                anomalies=result.get("anomalies", []),
            )
        except Exception as e:
            return EvaluationResult(
                status=RuleResultStatus.ERROR,
                rows_checked=0, rows_failed=0,
                duration_ms=int((time.perf_counter() - t0) * 1000),
                details={"error": f"{type(e).__name__}: {e}"},
            )
        finally:
            con.close()

    @abstractmethod
    def _run(self, con, escaped, params, sample_limit, context=None) -> dict[str, Any]:
        ...

    @staticmethod
    def _total_rows(con, escaped: str) -> int:
        return int(con.execute(
            f"SELECT COUNT(*) FROM read_parquet('{escaped}')"
        ).fetchone()[0])


# ============================================================
# Completeness
# ============================================================

class NotNullEvaluator(SqlEvaluator):
    rule_type = "completeness.not_null"

    def _run(self, con, escaped, params, sample_limit, context=None):
        col = quote_ident(params["column"])
        total = self._total_rows(con, escaped)

        rows_failed = int(con.execute(f"""
            SELECT COUNT(*) FILTER (WHERE {col} IS NULL)
            FROM read_parquet('{escaped}')
        """).fetchone()[0])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {col} IS NULL
                LIMIT {sample_limit}
            """)
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["column"],
                    "detected_value": None,
                    "expected_value": "not null",
                    "message": f"NULL in column '{params['column']}'",
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": total,
            "rows_failed": rows_failed,
            "details": {"total_rows": total},
            "anomalies": anomalies,
        }


class NotEmptyEvaluator(SqlEvaluator):
    rule_type = "completeness.not_empty"

    def _run(self, con, escaped, params, sample_limit, context=None):
        col = quote_ident(params["column"])
        total = self._total_rows(con, escaped)
        fails = f"{col} IS NULL OR TRIM(CAST({col} AS VARCHAR)) = ''"

        rows_failed = int(con.execute(f"""
            SELECT COUNT(*) FILTER (WHERE {fails})
            FROM read_parquet('{escaped}')
        """).fetchone()[0])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number, CAST({col} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {fails}
                LIMIT {sample_limit}
            """)
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["column"],
                    "detected_value": truncate(r[1]),
                    "expected_value": "non-empty",
                    "message": f"Empty or null value in column '{params['column']}'",
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": total,
            "rows_failed": rows_failed,
            "details": {"total_rows": total},
            "anomalies": anomalies,
        }


# ============================================================
# Uniqueness
# ============================================================

class UniqueEvaluator(SqlEvaluator):
    rule_type = "uniqueness.unique"

    def _run(self, con, escaped, params, sample_limit, context=None):
        col = quote_ident(params["column"])
        total = self._total_rows(con, escaped)

        row = con.execute(f"""
            WITH dupes AS (
                SELECT {col} AS dup_v
                FROM read_parquet('{escaped}')
                WHERE {col} IS NOT NULL
                GROUP BY {col}
                HAVING COUNT(*) > 1
            )
            SELECT
                (SELECT COUNT(*) FROM read_parquet('{escaped}')
                 WHERE {col} IS NOT NULL) AS checked,
                (SELECT COUNT(*) FROM read_parquet('{escaped}')
                 WHERE {col} IN (SELECT dup_v FROM dupes)) AS failed,
                (SELECT COUNT(*) FROM dupes) AS dup_value_count
        """).fetchone()
        rows_checked, rows_failed, dup_value_count = int(row[0]), int(row[1]), int(row[2])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                WITH dupes AS (
                    SELECT {col} AS dup_v
                    FROM read_parquet('{escaped}')
                    WHERE {col} IS NOT NULL
                    GROUP BY {col}
                    HAVING COUNT(*) > 1
                )
                SELECT file_row_number, CAST({col} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {col} IN (SELECT dup_v FROM dupes)
                LIMIT {sample_limit}
            """)
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["column"],
                    "detected_value": truncate(r[1]),
                    "expected_value": "unique",
                    "message": f"Duplicate value in column '{params['column']}'",
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": rows_checked,
            "rows_failed": rows_failed,
            "details": {
                "total_rows": total,
                "duplicate_value_count": dup_value_count,
            },
            "anomalies": anomalies,
        }


# ============================================================
# Validity
# ============================================================

class RegexEvaluator(SqlEvaluator):
    rule_type = "validity.regex"

    def _run(self, con, escaped, params, sample_limit, context=None):
        col = quote_ident(params["column"])
        pattern = params["pattern"]
        case_sensitive = params.get("case_sensitive", True)
        total = self._total_rows(con, escaped)

        # RE2 inline flag pour ignorer la casse.
        sql_pattern = escape_str(pattern if case_sensitive else f"(?i){pattern}")

        row = con.execute(f"""
            SELECT
                COUNT(*) FILTER (WHERE {col} IS NOT NULL) AS checked,
                COUNT(*) FILTER (
                    WHERE {col} IS NOT NULL
                      AND NOT REGEXP_MATCHES(CAST({col} AS VARCHAR), '{sql_pattern}')
                ) AS failed
            FROM read_parquet('{escaped}')
        """).fetchone()
        rows_checked, rows_failed = int(row[0]), int(row[1])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number, CAST({col} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {col} IS NOT NULL
                  AND NOT REGEXP_MATCHES(CAST({col} AS VARCHAR), '{sql_pattern}')
                LIMIT {sample_limit}
            """)
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["column"],
                    "detected_value": truncate(r[1]),
                    "expected_value": f"regex:{pattern}",
                    "message": f"Value does not match pattern '{pattern}'",
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": rows_checked,
            "rows_failed": rows_failed,
            "details": {"total_rows": total, "pattern": pattern},
            "anomalies": anomalies,
        }


class RangeEvaluator(SqlEvaluator):
    rule_type = "validity.range"

    def _run(self, con, escaped, params, sample_limit, context=None):
        col = quote_ident(params["column"])
        min_v = params.get("min")
        max_v = params.get("max")
        inclusive = params.get("inclusive", True)
        total = self._total_rows(con, escaped)

        conditions = []
        if min_v is not None:
            op = "<" if inclusive else "<="
            conditions.append(f"TRY_CAST({col} AS DOUBLE) {op} {float(min_v)}")
        if max_v is not None:
            op = ">" if inclusive else ">="
            conditions.append(f"TRY_CAST({col} AS DOUBLE) {op} {float(max_v)}")

        if not conditions:
            return {
                "rows_checked": 0, "rows_failed": 0,
                "details": {"total_rows": total, "note": "aucune borne définie"},
                "anomalies": [],
            }

        out_expr = " OR ".join(conditions)

        row = con.execute(f"""
            SELECT
                COUNT(*) FILTER (
                    WHERE {col} IS NOT NULL
                      AND TRY_CAST({col} AS DOUBLE) IS NOT NULL
                ) AS checked,
                COUNT(*) FILTER (
                    WHERE {col} IS NOT NULL
                      AND TRY_CAST({col} AS DOUBLE) IS NOT NULL
                      AND ({out_expr})
                ) AS failed,
                COUNT(*) FILTER (
                    WHERE {col} IS NOT NULL
                      AND TRY_CAST({col} AS DOUBLE) IS NULL
                ) AS cast_failures
            FROM read_parquet('{escaped}')
        """).fetchone()
        rows_checked, rows_failed, cast_failures = int(row[0]), int(row[1]), int(row[2])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number, CAST({col} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {col} IS NOT NULL
                  AND TRY_CAST({col} AS DOUBLE) IS NOT NULL
                  AND ({out_expr})
                LIMIT {sample_limit}
            """)
            expected = (
                f"[{min_v}, {max_v}]" if inclusive else f"({min_v}, {max_v})"
            )
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["column"],
                    "detected_value": truncate(r[1]),
                    "expected_value": expected,
                    "message": f"Value out of range {expected}",
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": rows_checked,
            "rows_failed": rows_failed,
            "details": {
                "total_rows": total,
                "cast_failures": cast_failures,
                "min": min_v, "max": max_v, "inclusive": inclusive,
            },
            "anomalies": anomalies,
        }


class InSetEvaluator(SqlEvaluator):
    rule_type = "validity.in_set"

    def _run(self, con, escaped, params, sample_limit, context=None):
        col = quote_ident(params["column"])
        values = params["values"]
        total = self._total_rows(con, escaped)

        literals = ", ".join("'" + escape_str(str(v)) + "'" for v in values)

        row = con.execute(f"""
            SELECT
                COUNT(*) FILTER (WHERE {col} IS NOT NULL) AS checked,
                COUNT(*) FILTER (
                    WHERE {col} IS NOT NULL
                      AND CAST({col} AS VARCHAR) NOT IN ({literals})
                ) AS failed
            FROM read_parquet('{escaped}')
        """).fetchone()
        rows_checked, rows_failed = int(row[0]), int(row[1])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number, CAST({col} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {col} IS NOT NULL
                  AND CAST({col} AS VARCHAR) NOT IN ({literals})
                LIMIT {sample_limit}
            """)
            allowed = ", ".join(str(v) for v in values[:10])
            if len(values) > 10:
                allowed += ", ..."
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["column"],
                    "detected_value": truncate(r[1]),
                    "expected_value": f"in {{{allowed}}}",
                    "message": "Value not in allowed set",
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": rows_checked,
            "rows_failed": rows_failed,
            "details": {"total_rows": total, "allowed_count": len(values)},
            "anomalies": anomalies,
        }


# ============================================================
# Consistency
# ============================================================

class ComparisonEvaluator(SqlEvaluator):
    rule_type = "consistency.comparison"

    def _run(self, con, escaped, params, sample_limit, context=None):
        left = quote_ident(params["left_column"])
        right = quote_ident(params["right_column"])
        op = params["operator"]
        tol = float(params.get("tolerance", 0.0))
        total = self._total_rows(con, escaped)

        evaluable = (
            f"{left} IS NOT NULL AND {right} IS NOT NULL "
            f"AND TRY_CAST({left} AS DOUBLE) IS NOT NULL "
            f"AND TRY_CAST({right} AS DOUBLE) IS NOT NULL"
        )

        # Tolérance : ne s'applique qu'à == et != (défini dans la doc).
        if op == "==":
            passes = (
                f"ABS(TRY_CAST({left} AS DOUBLE) - "
                f"TRY_CAST({right} AS DOUBLE)) <= {tol}"
            )
        elif op == "!=":
            passes = (
                f"ABS(TRY_CAST({left} AS DOUBLE) - "
                f"TRY_CAST({right} AS DOUBLE)) > {tol}"
            )
        else:
            passes = (
                f"TRY_CAST({left} AS DOUBLE) {op} "
                f"TRY_CAST({right} AS DOUBLE)"
            )

        row = con.execute(f"""
            SELECT
                COUNT(*) FILTER (WHERE {evaluable}) AS checked,
                COUNT(*) FILTER (WHERE {evaluable} AND NOT ({passes})) AS failed
            FROM read_parquet('{escaped}')
        """).fetchone()
        rows_checked, rows_failed = int(row[0]), int(row[1])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number,
                       CAST({left} AS VARCHAR), CAST({right} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {evaluable} AND NOT ({passes})
                LIMIT {sample_limit}
            """)
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["left_column"],
                    "detected_value": truncate(r[1]),
                    "expected_value": f"{op} {r[2]}",
                    "message": (
                        f"{params['left_column']}={r[1]} must be "
                        f"{op} {params['right_column']}={r[2]}"
                    ),
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": rows_checked,
            "rows_failed": rows_failed,
            "details": {
                "total_rows": total,
                "left_column": params["left_column"],
                "right_column": params["right_column"],
                "operator": op, "tolerance": tol,
            },
            "anomalies": anomalies,
        }


class DateOrderEvaluator(SqlEvaluator):
    rule_type = "consistency.date_order"

    def _run(self, con, escaped, params, sample_limit, context=None):
        earlier = quote_ident(params["earlier_column"])
        later = quote_ident(params["later_column"])
        allow_equal = params.get("allow_equal", True)
        total = self._total_rows(con, escaped)

        evaluable = (
            f"{earlier} IS NOT NULL AND {later} IS NOT NULL "
            f"AND TRY_CAST({earlier} AS TIMESTAMP) IS NOT NULL "
            f"AND TRY_CAST({later} AS TIMESTAMP) IS NOT NULL"
        )
        if allow_equal:
            violation = (
                f"TRY_CAST({earlier} AS TIMESTAMP) > "
                f"TRY_CAST({later} AS TIMESTAMP)"
            )
        else:
            violation = (
                f"TRY_CAST({earlier} AS TIMESTAMP) >= "
                f"TRY_CAST({later} AS TIMESTAMP)"
            )

        row = con.execute(f"""
            SELECT
                COUNT(*) FILTER (WHERE {evaluable}) AS checked,
                COUNT(*) FILTER (WHERE {evaluable} AND ({violation})) AS failed
            FROM read_parquet('{escaped}')
        """).fetchone()
        rows_checked, rows_failed = int(row[0]), int(row[1])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number,
                       CAST({earlier} AS VARCHAR), CAST({later} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {evaluable} AND ({violation})
                LIMIT {sample_limit}
            """)
            op_str = "<=" if allow_equal else "<"
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["earlier_column"],
                    "detected_value": truncate(r[1]),
                    "expected_value": f"{op_str} {r[2]}",
                    "message": (
                        f"{params['earlier_column']}={r[1]} must be "
                        f"{op_str} {params['later_column']}={r[2]}"
                    ),
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": rows_checked,
            "rows_failed": rows_failed,
            "details": {
                "total_rows": total,
                "earlier_column": params["earlier_column"],
                "later_column": params["later_column"],
                "allow_equal": allow_equal,
            },
            "anomalies": anomalies,
        }


class ConditionalRequiredEvaluator(SqlEvaluator):
    rule_type = "consistency.conditional_required"

    def _run(self, con, escaped, params, sample_limit, context=None):
        cond = quote_ident(params["condition_column"])
        cond_val_lit = escape_str(str(params["condition_value"]))
        req = quote_ident(params["required_column"])
        total = self._total_rows(con, escaped)

        # Population applicable : lignes où la condition matche.
        # Comparaison via VARCHAR pour être indépendant du type.
        applicable = f"CAST({cond} AS VARCHAR) = '{cond_val_lit}'"

        row = con.execute(f"""
            SELECT
                COUNT(*) FILTER (WHERE {applicable}) AS checked,
                COUNT(*) FILTER (WHERE {applicable} AND {req} IS NULL) AS failed
            FROM read_parquet('{escaped}')
        """).fetchone()
        rows_checked, rows_failed = int(row[0]), int(row[1])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number, CAST({cond} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {applicable} AND {req} IS NULL
                LIMIT {sample_limit}
            """)
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["required_column"],
                    "detected_value": (
                        f"{params['condition_column']}={r[1]}"
                    ),
                    "expected_value": f"{params['required_column']} is not null",
                    "message": (
                        f"When {params['condition_column']}="
                        f"{params['condition_value']}, "
                        f"{params['required_column']} must not be null"
                    ),
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": rows_checked,
            "rows_failed": rows_failed,
            "details": {
                "total_rows": total,
                "condition_column": params["condition_column"],
                "condition_value": params["condition_value"],
                "required_column": params["required_column"],
            },
            "anomalies": anomalies,
        }

# ============================================================
# Referential integrity
# ============================================================

class ForeignKeyExistsEvaluator(SqlEvaluator):
    """Chaque valeur non NULL de `column` doit exister dans
    `reference_column` du dataset référencé par `reference_dataset_id`.

    Le contexte doit contenir `reference_parquet_path`. S'il manque,
    la règle renvoie ERROR (pas FAILED) : on ne peut pas évaluer.
    """

    rule_type = "referential_integrity.foreign_key_exists"

    def _run(self, con, escaped, params, sample_limit, context=None):
        if not context or "reference_parquet_path" not in context:
            raise RuntimeError(
                "Missing reference_parquet_path in evaluation context"
            )

        col = quote_ident(params["column"])
        ref_col = quote_ident(params["reference_column"])
        ref_path = escape_str(context["reference_parquet_path"])
        total = self._total_rows(con, escaped)

        # Comparaison via VARCHAR pour être agnostique au type
        # (un FK peut être INT côté source et VARCHAR côté ref).
        row = con.execute(f"""
            SELECT
                COUNT(*) FILTER (WHERE {col} IS NOT NULL) AS checked,
                COUNT(*) FILTER (
                    WHERE {col} IS NOT NULL
                      AND NOT EXISTS (
                          SELECT 1 FROM read_parquet('{ref_path}') r
                          WHERE CAST(r.{ref_col} AS VARCHAR)
                              = CAST({col} AS VARCHAR)
                      )
                ) AS failed
            FROM read_parquet('{escaped}')
        """).fetchone()
        rows_checked, rows_failed = int(row[0]), int(row[1])

        anomalies = []
        if rows_failed > 0:
            cur = con.execute(f"""
                SELECT file_row_number, CAST({col} AS VARCHAR)
                FROM read_parquet('{escaped}', file_row_number=true)
                WHERE {col} IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM read_parquet('{ref_path}') r
                      WHERE CAST(r.{ref_col} AS VARCHAR)
                          = CAST({col} AS VARCHAR)
                  )
                LIMIT {sample_limit}
            """)
            anomalies = [
                {
                    "row_index": int(r[0]),
                    "column_name": params["column"],
                    "detected_value": truncate(r[1]),
                    "expected_value": (
                        f"exists in {params['reference_column']}"
                    ),
                    "message": (
                        f"Value {r[1]!r} not found in reference column "
                        f"'{params['reference_column']}'"
                    ),
                }
                for r in cur.fetchall()
            ]

        return {
            "rows_checked": rows_checked,
            "rows_failed": rows_failed,
            "details": {
                "total_rows": total,
                "reference_dataset_id": str(params.get("reference_dataset_id")),
                "reference_column": params["reference_column"],
            },
            "anomalies": anomalies,
        }

# ============================================================
# Registry
# ============================================================

EVALUATORS: dict[str, SqlEvaluator] = {
    e.rule_type: e
    for e in [
        NotNullEvaluator(),
        NotEmptyEvaluator(),
        UniqueEvaluator(),
        RegexEvaluator(),
        RangeEvaluator(),
        InSetEvaluator(),
        ComparisonEvaluator(),
        DateOrderEvaluator(),
        ConditionalRequiredEvaluator(),
        ForeignKeyExistsEvaluator(),
    ]
}