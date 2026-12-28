from ..paths import download, home

COMMIT = "184f1fcc5d1396a33c1cb8a05385a12e10a8ef86"
SOURCE = f"https://raw.githubusercontent.com/ClickHouse/ClickBench/{COMMIT}/duckdb/queries.sql"


class ClickBench:
    query_count = 43

    def queries(self, numbers: list[int], scale: float) -> dict[int, str]:
        """Return the queries. Upstream has no numbers, so they count from 1 in file order."""
        cache = home() / "queries" / "clickbench" / COMMIT / "queries.sql"
        lines = download(SOURCE, cache).read_text().splitlines()
        return {n: lines[n - 1] for n in numbers}
