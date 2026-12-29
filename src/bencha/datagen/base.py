from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path


class DataGenerator(ABC):
    """Creates the Parquet files of one benchmark."""

    has_options = True  # scale and layout, which downloaded data does not have

    @abstractmethod
    def steps(self, scale: float, **layout: int | str) -> list[Callable[[Path], None]]:
        """Split the work into steps that can run in any order and at the same time.

        Each step writes about one Parquet file to the directory of its table, under the root that
        it gets. The layout has row_group_mb, files and compression, or nothing without options.
        """

    def create(self, root: Path, scale: float, **layout: int | str) -> None:
        """Write one directory of Parquet files per table under root, which exists and is empty."""
        for step in self.steps(scale, **layout):
            step(root)
