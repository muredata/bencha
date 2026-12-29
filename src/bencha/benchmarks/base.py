from pathlib import Path


class Benchmark:
    """A set of queries in the DuckDB dialect, numbered from 1, in a folder of sql."""

    folder: str
    query_count: int

    def queries(self, numbers: list[int], scale: float) -> dict[int, str]:
        """Return {number: SQL} for these query numbers, which are known to exist.

        A query can have more than one statement, separated by semicolons.
        """
        folder = Path(__file__).with_name("sql") / self.folder
        return {n: (folder / f"{n:02}.sql").read_text(encoding="utf-8") for n in numbers}

    def select(self, only: list[int] | None = None) -> list[int]:
        """Return the query numbers to run, in order: all of them, or only the given ones."""
        if not only:
            return list(range(1, self.query_count + 1))
        if unknown := [n for n in only if not 1 <= n <= self.query_count]:
            raise ValueError(f"The queries go from 1 to {self.query_count}, not {unknown}")
        return sorted(set(only))
