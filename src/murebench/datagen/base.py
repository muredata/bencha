from abc import ABC, abstractmethod
from pathlib import Path


class DataGenerator(ABC):
    """Creates the Parquet files of one benchmark."""

    max_scale: float | None = None

    @abstractmethod
    def create(self, root: Path, scale: float) -> None:
        """Write one directory of Parquet files per table under root, which exists and is empty."""

    def check_scale(self, scale: float) -> None:
        if scale <= 0:
            raise ValueError("Scale must be above 0")
        if self.max_scale is not None and scale > self.max_scale:
            raise ValueError(f"Scale must be at most {self.max_scale} for this benchmark")
