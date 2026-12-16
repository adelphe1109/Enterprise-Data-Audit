from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass
class ConnectorResult:
    dataframe: pd.DataFrame
    metadata: dict[str, Any]


class BaseConnector(ABC):
    @abstractmethod
    def load(self, path: Path) -> ConnectorResult:
        ...