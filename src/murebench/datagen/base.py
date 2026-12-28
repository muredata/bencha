from abc import ABC, abstractmethod
from pathlib import Path


class DataGenerator(ABC):
    """Creates the Parquet files of one benchmark."""

    has_options = True  # scale and layout, which downloaded data does not have

    @abstractmethod
    def create(self, root: Path, scale: float, **layout: int | str) -> None:
        """Write one directory of Parquet files per table under root, which exists and is empty.

        The layout has row_group_mb and files, or nothing if the benchmark has no options.
        """
