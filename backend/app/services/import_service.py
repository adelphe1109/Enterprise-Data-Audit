import hashlib
from pathlib import Path
from uuid import UUID, uuid4

import pandas as pd
from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import DatasetImportError
from app.domain.profiling.type_inference import infer_column_type
from app.infrastructure.connectors.base import BaseConnector
from app.infrastructure.connectors.csv_connector import CSVConnector
from app.infrastructure.connectors.excel_connector import ExcelConnector
from app.infrastructure.db.models.enums import DataSourceType
from app.infrastructure.db.models.source import DataSource, Dataset
from app.infrastructure.storage.local import LocalStorage

CHUNK_SIZE = 1024 * 1024  # 1 Mo


class ImportService:
    def __init__(self, db: Session, storage: LocalStorage) -> None:
        self.db = db
        self.storage = storage

    async def import_file(
        self,
        file: UploadFile,
        source_type: DataSourceType | None = None,
    ) -> Dataset:
        source_type = source_type or self._infer_source_type(file.filename)
        self._validate_filename(file.filename, source_type)

        tmp_path = self.storage.temp_upload_path(file.filename or "upload")
        try:
            size = await self._stream_to_disk(file, tmp_path)

            connector = self._get_connector(source_type)
            result = connector.load(tmp_path)
            df = result.dataframe

            if len(df.columns) == 0:
                raise DatasetImportError("Le fichier ne contient aucune colonne.")

            type_report = {
                str(col): infer_column_type(df[col]) for col in df.columns
            }

            dataset_id = uuid4()
            parquet_path = self.storage.dataset_parquet_path(dataset_id)
            self._write_parquet(df, type_report, parquet_path)
            snapshot_hash = self._sha256(parquet_path)

            data_source = DataSource(
                name=file.filename or "upload",
                source_type=source_type,
                config={
                    "original_filename": file.filename,
                    "file_size_bytes": size,
                },
            )
            self.db.add(data_source)
            self.db.flush()

            dataset = Dataset(
                id=dataset_id,
                data_source_id=data_source.id,
                name=file.filename or f"dataset_{dataset_id}",
                storage_path=str(parquet_path),
                snapshot_hash=snapshot_hash,
                row_count=len(df),
                column_count=len(df.columns),
                extra_metadata={
                    "type_report": type_report,
                    "connector_metadata": result.metadata,
                },
            )
            self.db.add(dataset)
            self.db.commit()
            self.db.refresh(dataset)
            return dataset
        except Exception:
            self.db.rollback()
            # Si le Parquet a été écrit avant l'échec, on nettoie.
            if "dataset_id" in locals():
                self.storage.dataset_dir_cleanup(dataset_id)
            raise
        finally:
            tmp_path.unlink(missing_ok=True)

    # --- internes ---

    def _infer_source_type(self, filename: str | None) -> DataSourceType:
        if not filename:
            raise DatasetImportError("Nom de fichier manquant.")
        ext = Path(filename).suffix.lower()
        if ext == ".csv":
            return DataSourceType.CSV
        if ext in {".xlsx", ".xls"}:
            return DataSourceType.XLSX
        raise DatasetImportError(
            f"Extension '{ext}' non supportée. Attendu : .csv, .xlsx, .xls."
        )

    def _validate_filename(self, filename: str | None, source_type: DataSourceType) -> None:
        if not filename:
            raise DatasetImportError("Nom de fichier manquant.")
        ext = Path(filename).suffix.lower()
        allowed = {
            DataSourceType.CSV: {".csv"},
            DataSourceType.XLSX: {".xlsx", ".xls"},
        }[source_type]
        if ext not in allowed:
            raise DatasetImportError(
                f"Extension '{ext}' incompatible avec le type {source_type.value}."
            )

    async def _stream_to_disk(self, file: UploadFile, path: Path) -> int:
        max_bytes = get_settings().max_upload_mb * 1024 * 1024
        size = 0
        with open(path, "wb") as f:
            while chunk := await file.read(CHUNK_SIZE):
                size += len(chunk)
                if size > max_bytes:
                    raise DatasetImportError(
                        f"Fichier trop volumineux (max {get_settings().max_upload_mb} Mo)."
                    )
                f.write(chunk)
        if size == 0:
            raise DatasetImportError("Fichier vide.")
        return size

    def _get_connector(self, source_type: DataSourceType) -> BaseConnector:
        if source_type == DataSourceType.CSV:
            return CSVConnector()
        if source_type == DataSourceType.XLSX:
            return ExcelConnector()
        raise DatasetImportError(f"Connecteur non implémenté : {source_type}")

    def _write_parquet(
        self,
        df: pd.DataFrame,
        type_report: dict[str, dict],
        path: Path,
    ) -> None:
        """Cast les colonnes propres, garde les autres en string."""
        out = pd.DataFrame(index=df.index)
        for col in df.columns:
            info = type_report[str(col)]
            if info["confidence"] == 1.0 and info["inferred_type"] != "string":
                out[col] = self._cast_series(df[col], info["inferred_type"])
            else:
                out[col] = df[col]
        out.to_parquet(path, index=False)

    @staticmethod
    def _cast_series(series: pd.Series, inferred: str) -> pd.Series:
        if inferred == "integer":
            return pd.to_numeric(series, errors="coerce").astype("Int64")
        if inferred == "float":
            return pd.to_numeric(series, errors="coerce")
        if inferred == "boolean":
            mapping = {
                "true": True, "True": True, "1": True,
                "false": False, "False": False, "0": False,
            }
            return series.map(mapping).astype("boolean")
        if inferred in ("date", "timestamp"):
            return pd.to_datetime(series, errors="coerce")
        return series

    @staticmethod
    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()