"""Adapter that implements the `FoodTruckSource` port on top of the DataSF API."""

from app.application.ports import CatalogSnapshot
from app.domain.services import FoodCategoryClassifier
from app.infrastructure.acl_mapper import map_rows
from app.infrastructure.datasf_client import DataSFClient


class DataSFFoodTruckSource:
    def __init__(self, client: DataSFClient, classifier: FoodCategoryClassifier) -> None:
        self._client = client
        self._classifier = classifier

    async def fetch_snapshot(self) -> CatalogSnapshot:
        rows = await self._client.fetch_all_rows()
        return map_rows(rows, self._classifier)
