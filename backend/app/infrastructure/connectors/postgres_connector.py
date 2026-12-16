import time
from typing import Any

import duckdb
import psycopg

from app.core.exceptions import AuditError


class PostgresConnectionError(AuditError):
    """La source PostgreSQL n'est pas joignable."""


class PostgresAuthError(AuditError):
    """Identifiants refusés."""


class PostgresSourceNotFoundError(AuditError):
    """Base ou schéma introuvable."""


def test_connection(
    host: str, port: int, database: str, user: str, password: str
) -> dict[str, Any]:
    """
    Ouvre une connexion psycopg, exécute SELECT version(), ferme.
    Retourne {"ok": True, "server_version": ..., "duration_ms": ...}.
    Lève une exception typée en cas d'échec.
    """
    t0 = time.perf_counter()
    try:
        with psycopg.connect(
            host=host,
            port=port,
            dbname=database,
            user=user,
            password=password,
            connect_timeout=5,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version()")
                row = cur.fetchone()
                version = row[0] if row else "unknown"
    except psycopg.OperationalError as e:
        msg = str(e).lower()
        if "password authentication failed" in msg or "authentication" in msg:
            raise PostgresAuthError("Authentification refusée.") from e
        if "does not exist" in msg:
            raise PostgresSourceNotFoundError(
                f"Base '{database}' introuvable."
            ) from e
        if "could not translate host name" in msg or "connection refused" in msg:
            raise PostgresConnectionError(
                f"Hôte '{host}:{port}' injoignable."
            ) from e
        raise PostgresConnectionError(f"Échec de connexion : {e}") from e
    duration_ms = int((time.perf_counter() - t0) * 1000)
    return {"ok": True, "server_version": version, "duration_ms": duration_ms}


def list_tables(
    host: str, port: int, database: str, user: str, password: str
) -> list[dict[str, Any]]:
    """
    Retourne la liste des tables exposées (schémas système exclus),
    avec leurs colonnes et une estimation du nombre de lignes.
    """
    try:
        with psycopg.connect(
            host=host, port=port, dbname=database, user=user, password=password,
            connect_timeout=5,
        ) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        n.nspname  AS schema_name,
                        c.relname  AS table_name,
                        c.reltuples::bigint AS row_estimate
                    FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                    WHERE c.relkind IN ('r', 'p')
                      AND n.nspname NOT IN ('pg_catalog', 'information_schema',
                                            'pg_toast')
                    ORDER BY n.nspname, c.relname
                    """
                )
                tables = cur.fetchall()

                result: list[dict[str, Any]] = []
                for schema_name, table_name, row_estimate in tables:
                    cur.execute(
                        """
                        SELECT column_name, data_type, is_nullable
                        FROM information_schema.columns
                        WHERE table_schema = %s AND table_name = %s
                        ORDER BY ordinal_position
                        """,
                        (schema_name, table_name),
                    )
                    columns = [
                        {
                            "name": c[0],
                            "type": c[1],
                            "nullable": c[2] == "YES",
                        }
                        for c in cur.fetchall()
                    ]
                    result.append(
                        {
                            "schema": schema_name,
                            "name": table_name,
                            "row_estimate": int(row_estimate or 0),
                            "columns": columns,
                        }
                    )
                return result
    except psycopg.OperationalError as e:
        raise PostgresConnectionError(f"Échec listing : {e}") from e


def snapshot_table_to_parquet(
    *,
    host: str, port: int, database: str, user: str, password: str,
    schema: str, table: str, output_path: str,
    row_limit: int | None = None,
) -> int:
    """
    Extrait une table vers Parquet via DuckDB ATTACH (READ_ONLY).
    Retourne le nombre de lignes écrites.
    """
    # Validation stricte des identifiants (le nom de table ne peut pas contenir
    # de quote ou de point-virgule). Le listing a déjà filtré les tables
    # exposées, mais on revalide par défense en profondeur.
    for ident in (schema, table):
        if not ident or any(c in ident for c in "'\";"):
            raise AuditError(f"Identifiant SQL invalide : {ident!r}")

    dsn = (
        f"host={host} port={port} dbname={database} "
        f"user={user} password={password}"
    )
    # ATTACH interdit dans une transaction ouverte ; on ouvre une connexion
    # DuckDB dédiée, hors SQLAlchemy.
    con = duckdb.connect()
    try:
        # INSTALL si pas déjà fait (idempotent au niveau de l'extension)
        con.execute("INSTALL postgres_scanner")
        con.execute("LOAD postgres_scanner")
        con.execute(f"ATTACH '{dsn}' AS pg (TYPE POSTGRES, READ_ONLY)")

        limit_clause = f" LIMIT {int(row_limit)}" if row_limit else ""
        out_esc = output_path.replace("'", "''")
        con.execute(
            f"COPY (SELECT * FROM pg.{schema}.{table}{limit_clause}) "
            f"TO '{out_esc}' (FORMAT PARQUET)"
        )
        row = con.execute(
            f"SELECT COUNT(*) FROM read_parquet('{out_esc}')"
        ).fetchone()
        con.execute("DETACH pg")
        return int(row[0]) if row else 0
    finally:
        con.close()