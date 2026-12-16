from pathlib import Path
from typing import Any

import duckdb

from app.core.exceptions import AuditError

DUCKDB_TO_LOGICAL: dict[str, str] = {
    "BIGINT": "integer", "INTEGER": "integer", "SMALLINT": "integer",
    "TINYINT": "integer", "HUGEINT": "integer", "UBIGINT": "integer",
    "UINTEGER": "integer", "USMALLINT": "integer", "UTINYINT": "integer",
    "DOUBLE": "float", "FLOAT": "float", "REAL": "float", "DECIMAL": "float",
    "BOOLEAN": "boolean",
    "DATE": "date",
    "TIMESTAMP": "timestamp", "TIMESTAMP WITH TIME ZONE": "timestamp",
    "TIMESTAMPTZ": "timestamp",
    "VARCHAR": "string", "TEXT": "string", "CHAR": "string",
}

# Patterns "simples" pour lesquels un taux partiel (0.5 ≤ r < 1.0) signale
# une colonne majoritairement de ce format avec des exceptions à investiguer.
SUSPICIOUS_PATTERNS: dict[str, dict[str, str]] = {
    "email": {
        "regex": r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$",
        "meaning": "Email",
    },
    "phone_fr": {
        "regex": r"^(?:\+33|0)[1-9](?:[\s.-]?[0-9]{2}){4}$",
        "meaning": "Téléphone français",
    },
    "leading_zeros": {
        "regex": r"^0[0-9]+$",
        "meaning": "Valeur numérique avec zéro en tête",
    },
}


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


class Profiler:
    def profile(self, parquet_path: Path) -> dict[str, Any]:
        if not parquet_path.exists():
            raise AuditError(f"Fichier Parquet introuvable : {parquet_path}")

        con = duckdb.connect()
        try:
            escaped = str(parquet_path).replace("'", "''")

            row_count = int(con.execute(
                f"SELECT COUNT(*) FROM read_parquet('{escaped}')"
            ).fetchone()[0])

            schema_rows = con.execute(
                f"DESCRIBE SELECT * FROM read_parquet('{escaped}')"
            ).fetchall()

            col_idents = [quote_ident(r[0]) for r in schema_rows]
            distinct_expr = ", ".join(col_idents)
            distinct_rows = int(con.execute(
                f"SELECT COUNT(*) FROM ("
                f"  SELECT DISTINCT {distinct_expr} "
                f"  FROM read_parquet('{escaped}')"
                f")"
            ).fetchone()[0])
            duplicate_row_count = row_count - distinct_rows

            columns = []
            for row in schema_rows:
                col_name, col_type = row[0], row[1]
                col_id = quote_ident(col_name)
                columns.append(
                    self._profile_column(con, escaped, col_name, col_type, col_id, row_count)
                )

            return {
                "row_count": row_count,
                "column_count": len(schema_rows),
                "duplicate_row_count": duplicate_row_count,
                "duplicate_row_rate": (
                    duplicate_row_count / row_count if row_count else 0.0
                ),
                "columns": columns,
            }
        finally:
            con.close()

    # --- internes ---

    def _profile_column(
        self, con: duckdb.DuckDBPyConnection, escaped: str,
        col_name: str, col_type: str, col_id: str, row_count: int,
    ) -> dict[str, Any]:
        stats = con.execute(f"""
            SELECT
                COUNT(*) FILTER (WHERE {col_id} IS NULL) AS null_count,
                COUNT(DISTINCT {col_id})                AS distinct_count,
                MIN({col_id})::VARCHAR                  AS min_value,
                MAX({col_id})::VARCHAR                  AS max_value,
                AVG(TRY_CAST({col_id} AS DOUBLE))       AS mean_val,
                STDDEV_POP(TRY_CAST({col_id} AS DOUBLE)) AS std_val,
                QUANTILE_CONT(TRY_CAST({col_id} AS DOUBLE), 0.25) AS q1,
                QUANTILE_CONT(TRY_CAST({col_id} AS DOUBLE), 0.75) AS q3,
                QUANTILE_CONT(TRY_CAST({col_id} AS DOUBLE), 0.50) AS p50,
                QUANTILE_CONT(TRY_CAST({col_id} AS DOUBLE), 0.95) AS p95,
                QUANTILE_CONT(TRY_CAST({col_id} AS DOUBLE), 0.99) AS p99
            FROM read_parquet('{escaped}')
        """).fetchone()

        null_count = int(stats[0])
        distinct_count = int(stats[1])
        min_value, max_value = stats[2], stats[3]
        mean_val = float(stats[4]) if stats[4] is not None else None
        std_val = float(stats[5]) if stats[5] is not None else None
        q1, q3 = stats[6], stats[7]
        p50, p95, p99 = stats[8], stats[9], stats[10]

        non_null_count = row_count - null_count
        null_rate = null_count / row_count if row_count else 0.0
        unique_rate = distinct_count / non_null_count if non_null_count else 0.0

        logical_type = DUCKDB_TO_LOGICAL.get(col_type, "string")
        extra: dict[str, Any] = {"duckdb_type": col_type}
        outlier_count = 0
        outlier_method: str | None = None

        # --- stats numériques ---
        if logical_type in ("integer", "float") and q1 is not None and q3 is not None:
            q1_f, q3_f = float(q1), float(q3)
            iqr = q3_f - q1_f
            lower = q1_f - 1.5 * iqr
            upper = q3_f + 1.5 * iqr

            extra["percentiles"] = {
                "p50": float(p50) if p50 is not None else None,
                "p95": float(p95) if p95 is not None else None,
                "p99": float(p99) if p99 is not None else None,
            }
            extra["iqr"] = {
                "q1": q1_f, "q3": q3_f, "iqr": iqr,
                "lower": lower, "upper": upper,
            }
            outlier_count = int(con.execute(f"""
                SELECT COUNT(*) FROM read_parquet('{escaped}')
                WHERE TRY_CAST({col_id} AS DOUBLE) IS NOT NULL
                  AND (TRY_CAST({col_id} AS DOUBLE) < {lower}
                       OR TRY_CAST({col_id} AS DOUBLE) > {upper})
            """).fetchone()[0])
            outlier_method = "iqr"

        # --- formats suspects (colonnes texte uniquement) ---
        if logical_type == "string" and non_null_count > 0:
            extra["suspicious_formats"] = self._detect_suspicious_formats(
                con, escaped, col_id, non_null_count
            )

        return {
            "column_name": col_name,
            "duckdb_type": col_type,
            "null_count": null_count,
            "null_rate": null_rate,
            "distinct_count": distinct_count,
            "unique_rate": unique_rate,
            "min_value": min_value,
            "max_value": max_value,
            "mean": mean_val,
            "std_dev": std_val,
            "outlier_count": outlier_count,
            "outlier_method": outlier_method,
            "stats": extra,
        }

    def _detect_suspicious_formats(
        self, con: duckdb.DuckDBPyConnection, escaped: str,
        col_id: str, non_null_count: int,
    ) -> list[dict[str, Any]]:
        findings: list[dict[str, Any]] = []

        for name, config in SUSPICIOUS_PATTERNS.items():
            regex = config["regex"].replace("'", "''")
            matching = int(con.execute(f"""
                SELECT COUNT(*) FROM read_parquet('{escaped}')
                WHERE {col_id} IS NOT NULL
                  AND REGEXP_MATCHES(CAST({col_id} AS VARCHAR), '{regex}')
            """).fetchone()[0])
            if matching == 0:
                continue
            rate = matching / non_null_count
            if 0.5 <= rate < 1.0:
                findings.append({
                    "pattern": name,
                    "meaning": config["meaning"],
                    "matching": matching,
                    "total": non_null_count,
                    "non_matching": non_null_count - matching,
                    "match_rate": round(rate, 4),
                })

        date_finding = self._check_date_formats(con, escaped, col_id, non_null_count)
        if date_finding is not None:
            findings.append(date_finding)

        return findings

    def _check_date_formats(
        self, con: duckdb.DuckDBPyConnection, escaped: str,
        col_id: str, non_null_count: int,
    ) -> dict[str, Any] | None:
        row = con.execute(f"""
            SELECT
                COUNT(*) FILTER (
                    WHERE {col_id} IS NOT NULL
                      AND REGEXP_MATCHES(CAST({col_id} AS VARCHAR), '^\\d{{4}}-\\d{{2}}-\\d{{2}}$')
                ) AS iso_count,
                COUNT(*) FILTER (
                    WHERE {col_id} IS NOT NULL
                      AND REGEXP_MATCHES(CAST({col_id} AS VARCHAR), '^\\d{{1,2}}[/-]\\d{{1,2}}[/-]\\d{{2,4}}$')
                ) AS non_iso_count
            FROM read_parquet('{escaped}')
        """).fetchone()
        iso_count, non_iso_count = int(row[0]), int(row[1])
        date_like = iso_count + non_iso_count

        if date_like / non_null_count < 0.5:
            return None  # pas une colonne date

        if iso_count > 0 and non_iso_count > 0:
            return {
                "pattern": "mixed_date_formats",
                "meaning": "Formats de date mélangés (ISO et non-ISO)",
                "iso_count": iso_count,
                "non_iso_count": non_iso_count,
                "total": non_null_count,
                "match_rate": round(date_like / non_null_count, 4),
            }
        if iso_count == 0 and non_iso_count > 0:
            return {
                "pattern": "non_iso_dates",
                "meaning": "Dates au format non-ISO (JJ/MM/AAAA ou JJ-MM-AAAA)",
                "iso_count": 0,
                "non_iso_count": non_iso_count,
                "total": non_null_count,
                "match_rate": round(non_iso_count / non_null_count, 4),
            }
        return None  # tout ISO = propre