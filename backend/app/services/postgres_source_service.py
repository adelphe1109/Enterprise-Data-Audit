from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.exceptions import AuditError
from app.domain.profiling.type_inference import infer_column_type
from app.infrastructure.connectors.postgres_connector import (
    list_tables,
    snapshot_table_to_parquet,
    test_connection as _test_connection,
)
from app.infrastructure.db.models.enums import DataSourceType
from app.infrastructure.db.models.source import DataSource, Dataset
from app.infrastructure.storage.local import LocalStorage

import duckdb


class PostgresSourceService:
    def __init__(self, db: Session, storage: LocalStorage) -> None:
        self.db = db
        self.storage = storage

    # --- test sans persistance ---

    def test_connection(
        self, *, host: str, port: int, database: str, user: str, password: str
    ) -> dict:
        return _test_connection(host, port, database, user, password)

    # --- création de la source chiffrée ---

    def create_source(
        self, *, name: str, host: str, port: int, database: str,
        user: str, password: str,
    ) -> DataSource:
        # 1. On teste d'abord : on ne persiste pas des credentials qui ne marchent pas.
        _test_connection(host, port, database, user, password)

        # 2. On chiffre et on persiste.
        source = DataSource(
            name=name,
            source_type=DataSourceType.POSTGRES,
            config={
                "host": host,
                "port": port,
                "database": database,
                "user": user,
                "password_encrypted": encrypt_secret(password),
            },
        )
        self.db.add(source)
        self.db.commit()
        self.db.refresh(source)
        return source

    # --- listing des tables ---

    def list_tables(self, source: DataSource) -> list[dict]:
        creds = self._credentials(source)
        return list_tables(**creds)

    # --- snapshot ---

    def snapshot_table(
        self, source: DataSource, *, schema: str, table: str,
        row_limit: int | None = None,
    ) -> Dataset:
        # Validation : la table doit être dans le listing exposé.
        # On ne laisse pas un client extraire une table arbitraire.
        exposed = self.list_tables(source)
        if not any(
            t["schema"] == schema and t["name"] == table for t in exposed
        ):
            raise AuditError(
                f"Table '{schema}.{table}' non exposée par cette source."
            )

        creds = self._credentials(source)
        dataset_id = uuid4()
        parquet_path = self.storage.dataset_parquet_path(dataset_id)
        try:
            rows_written = snapshot_table_to_parquet(
                **creds, schema=schema, table=table,
                output_path=str(parquet_path), row_limit=row_limit,
            )
            snapshot_hash = self._sha256(parquet_path)

            dataset = Dataset(
                id=dataset_id,
                data_source_id=source.id,
                name=f"{source.name}::{schema}.{table}",
                storage_path=str(parquet_path),
                snapshot_hash=snapshot_hash,
                row_count=rows_written,
                column_count=self._column_count(parquet_path),
                extra_metadata={
                    "postgres": {
                        "schema": schema,
                        "table": table,
                        "row_limit": row_limit,
                    }
                },
            )
            self.db.add(dataset)
            self.db.commit()
            self.db.refresh(dataset)
            return dataset
        except Exception:
            self.db.rollback()
            self.storage.dataset_dir_cleanup(dataset_id)
            raise

    # --- helpers ---

    def _credentials(self, source: DataSource) -> dict:
        if source.source_type != DataSourceType.POSTGRES:
            raise AuditError("Source non-PostgreSQL.")
        cfg = source.config
        try:
            return {
                "host": cfg["host"],
                "port": int(cfg["port"]),
                "database": cfg["database"],
                "user": cfg["user"],
                "password": decrypt_secret(cfg["password_encrypted"]),
            }
        except KeyError as e:
            raise AuditError(f"Config incomplète : champ manquant {e}.") from e

    @staticmethod
    def _sha256(path) -> str:
        import hashlib
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def _column_count(path) -> int:
        con = duckdb.connect()
        try:
            escaped = str(path).replace("'", "''")
            rows = con.execute(
                f"DESCRIBE SELECT * FROM read_parquet('{escaped}')"
            ).fetchall()
            return len(rows)
        finally:
            con.close()