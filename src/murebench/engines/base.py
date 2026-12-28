from abc import ABC, abstractmethod


class Engine(ABC):
    """Runs SQL over registered tables. Creating one starts the engine and sets its version."""

    dialect: str  # SQLGlot dialect that the queries are translated to
    version: str
    runtime_version: str | None = None  # of the managed platform, such as Databricks 18.0
    settings: dict[str, str | None] = {}  # what affects speed on this platform, for the result

    @abstractmethod
    def register(self, name: str, location: str, format: str) -> None:
        """Make the table at location available to queries under this name."""

    @abstractmethod
    def query(self, sql: str) -> int:
        """Run the query, fetch the full answer and return its number of rows."""

    def reader(self, format: str) -> str | None:
        """Name the library that reads the format and its version, or None if it can't be known."""
        return None

    def close(self) -> None:  # noqa: B027
        """Release resources. Engines that hold none can leave this out."""
