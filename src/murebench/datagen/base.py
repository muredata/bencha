from abc import ABC, abstractmethod
from pathlib import Path


class DataGenerator(ABC):
    """Creates the Parquet files of one benchmark."""

    has_scale = True

    @abstractmethod
    def create(self, root: Path, scale: float) -> None:
        """Write one directory of Parquet files per table under root, which exists and is empty."""
