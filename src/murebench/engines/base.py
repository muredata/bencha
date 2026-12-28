from abc import ABC, abstractmethod


class Engine(ABC):
    """Runs SQL over registered tables. Creating one starts the engine and sets its version."""

    dialect: str  # SQLGlot dialect that the queries are translated to
    version: str
    settings: dict[str, str | None] = {}  # what affects speed on this platform, for the result

    @abstractmethod
    def register(self, name: str, location: str, format: str) -> None:
        """Make the table at location available to queries under this name."""

    @abstractmethod
    def query(self, sql: str) -> int:
        """Run the query, fetch the full answer and return its number of rows."""

    def close(self) -> None:  # noqa: B027
        """Release resources. Engines that hold none can leave this out."""
