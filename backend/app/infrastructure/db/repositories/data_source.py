from sqlalchemy import select

from app.infrastructure.db.models.source import DataSource
from app.infrastructure.db.repositories.base import BaseRepository


class DataSourceRepository(BaseRepository[DataSource]):
    model = DataSource

    def list_active(self) -> list[DataSource]:
        return list(
            self.session.scalars(
                select(DataSource).where(DataSource.is_active.is_(True))
            )
        )