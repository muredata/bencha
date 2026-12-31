from abc import ABC, abstractmethod
from collections.abc import Sized


class Engine(ABC):
    """Runs SQL over registered tables. Creating one starts the engine and sets its version.

    It takes the settings of the engine by name, and raises ValueError for one that can't apply.
    """

    dialect: str  # SQLGlot dialect that the queries are translated to
    version: str
    runtime_version: str | None = None  # of the managed platform, such as Databricks 18.0
    java_version: str | None = None  # of the engines that run on Java
    managed = False  # if a cluster that Bencha can't see runs the queries
    settings: dict[str, str | None] = {}  # what affects speed on this platform, for the result

    @property
    def cores(self) -> int | None:
        """How many cores a query can use, as the engine tells it, or None if it doesn't."""
        return None

    @abstractmethod
    def register(self, name: str, location: str, format: str) -> None:
        """Make the table at location available to queries under this name."""

    @abstractmethod
    def query(self, sql: str) -> Sized:
        """Run the query and return the full answer. This is what gets timed."""

    def rows(self, answer: Sized) -> list[tuple]:
        """Return the rows of an answer. Engines that answer with rows can leave this out."""
        return answer

    def reader(self, format: str) -> str | None:
        """Name the library that reads Delta or Iceberg and its version, or None if unknown."""
        return None

    def close(self) -> None:  # noqa: B027
        """Release resources. Engines that hold none can leave this out."""
