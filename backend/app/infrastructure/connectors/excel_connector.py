from pathlib import Path

import pandas as pd

from app.core.exceptions import DatasetImportError
from app.infrastructure.connectors.base import BaseConnector, ConnectorResult


class ExcelConnector(BaseConnector):
    def load(self, path: Path) -> ConnectorResult:
        try:
            xl = pd.ExcelFile(path, engine="openpyxl")
        except Exception as e:  # openpyxl lève des types variés
            raise DatasetImportError(f"Excel illisible : {e}") from e

        # MVP : première feuille uniquement. Le nom est exposé pour debug.
        sheet_name = xl.sheet_names[0]
        try:
            df = xl.parse(
                sheet_name,
                dtype=str,
                keep_default_na=False,
                na_values=[""],
            )
        except Exception as e:
            raise DatasetImportError(
                f"Lecture de la feuille '{sheet_name}' impossible : {e}"
            ) from e

        return ConnectorResult(
            dataframe=df,
            metadata={
                "row_count": int(len(df)),
                "column_count": int(len(df.columns)),
                "format": "xlsx",
                "sheet_name": sheet_name,
                "available_sheets": xl.sheet_names,
            },
        )