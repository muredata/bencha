"""TPC-H and TPC-DS queries both come from the DuckDB repository."""

from pathlib import Path

from ..paths import download, home

DUCKDB = "v2.0.1"
SOURCE = f"https://raw.githubusercontent.com/duckdb/duckdb/{DUCKDB}/extension"


def query(benchmark: str, path: str) -> str:
    """Return a query file, given its path under DuckDB's extension directory."""
    cache = home() / "queries" / benchmark / DUCKDB / Path(path).name
    return download(f"{SOURCE}/{path}", cache).read_text()
