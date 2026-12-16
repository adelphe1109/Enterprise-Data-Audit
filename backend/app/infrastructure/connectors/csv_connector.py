from pathlib import Path

import pandas as pd

from app.core.exceptions import DatasetImportError
from app.infrastructure.connectors.base import BaseConnector, ConnectorResult


class CSVConnector(BaseConnector):
    def load(self, path: Path) -> ConnectorResult:
        try:
            df = pd.read_csv(
                path,
                dtype=str,
                keep_default_na=False,   # "NA", "null" restent des chaînes
                na_values=[""],          # seule la chaîne vide devient NaN
            )
        except pd.errors.EmptyDataError as e:
            raise DatasetImportError("Fichier CSV vide.") from e
        except pd.errors.ParserError as e:
            raise DatasetImportError(f"CSV invalide : {e}") from e
        except UnicodeDecodeError as e:
            raise DatasetImportError(
                "Encodage non supporté (UTF-8 attendu)."
            ) from e

        return ConnectorResult(
            dataframe=df,
            metadata={
                "row_count": int(len(df)),
                "column_count": int(len(df.columns)),
                "format": "csv",
            },
        )