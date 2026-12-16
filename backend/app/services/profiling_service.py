from uuid import UUID

from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AuditError
from app.domain.profiling.profiler import DUCKDB_TO_LOGICAL, Profiler
from app.infrastructure.db.models.profiling import ColumnProfile, DatasetProfile
from app.infrastructure.db.models.source import Dataset

PROFILER_VERSION = "1.0"


class ProfilingService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.profiler = Profiler()

    def profile_dataset(self, dataset_id: UUID) -> DatasetProfile:
        dataset = self.db.get(Dataset, dataset_id)
        if dataset is None:
            raise AuditError("Dataset introuvable.")

        # Le profilage nécessite le fichier Parquet — on échoue tôt sinon.
        from pathlib import Path
        parquet_path = Path(dataset.storage_path)
        if not parquet_path.exists():
            raise AuditError(f"Fichier Parquet introuvable : {parquet_path}")

        result = self.profiler.profile(parquet_path)
        type_report = (dataset.extra_metadata or {}).get("type_report", {})

        profile = DatasetProfile(
            dataset_id=dataset.id,
            row_count=result["row_count"],
            column_count=result["column_count"],
            duplicate_row_count=result["duplicate_row_count"],
            duplicate_row_rate=result["duplicate_row_rate"],
            profiler_version=PROFILER_VERSION,
        )
        self.db.add(profile)
        self.db.flush()

        for i, col_stats in enumerate(result["columns"]):
            col_name = col_stats["column_name"]
            report = type_report.get(col_name)

            if report is not None:
                # CSV/XLSX : on a un rapport d'inférence du J3.
                inferred_type = report.get("inferred_type", "string")
                confidence = float(report.get("confidence", 1.0))
            else:
                # Snapshot PG : on dérive du type DuckDB.
                inferred_type = DUCKDB_TO_LOGICAL.get(
                    col_stats["duckdb_type"], "string"
                )
                confidence = 1.0

            self.db.add(ColumnProfile(
                dataset_profile_id=profile.id,
                column_name=col_name,
                position=i,
                inferred_type=inferred_type,
                type_confidence=confidence,
                is_nullable=col_stats["null_count"] > 0,
                null_count=col_stats["null_count"],
                null_rate=col_stats["null_rate"],
                distinct_count=col_stats["distinct_count"],
                unique_rate=col_stats["unique_rate"],
                min_value=col_stats["min_value"],
                max_value=col_stats["max_value"],
                mean=col_stats["mean"],
                std_dev=col_stats["std_dev"],
                outlier_count=col_stats["outlier_count"],
                outlier_method=col_stats["outlier_method"],
                stats=col_stats["stats"],   # contient duckdb_type + percentiles + iqr + suspicious_formats
            ))

        self.db.commit()

        # Reload avec joinedload pour renvoyer les colonnes à l'API.
        loaded = (
            self.db.query(DatasetProfile)
            .options(joinedload(DatasetProfile.columns))
            .filter(DatasetProfile.id == profile.id)
            .first()
        )
        return loaded