"""Benchmark queries, downloaded from pinned upstream versions and translated with SQLGlot.

The query text is not part of this repository: the ClickBench licence is non-commercial, and
the TPC has its own terms.
"""

import sqlglot

from .paths import download, home

DUCKDB = "v2.0.1"
CLICKBENCH = "184f1fcc5d1396a33c1cb8a05385a12e10a8ef86"
GITHUB = "https://raw.githubusercontent.com"

SOURCES = {
    "tpch": f"{GITHUB}/duckdb/duckdb/{DUCKDB}/extension/tpch/dbgen/queries",
    "tpcds": f"{GITHUB}/duckdb/duckdb/{DUCKDB}/extension/tpcds/dsdgen/queries",
    "clickbench": f"{GITHUB}/ClickHouse/ClickBench/{CLICKBENCH}/duckdb/queries.sql",
}
COUNTS = {"tpch": 22, "tpcds": 99, "clickbench": 43}


def load(benchmark: str, scale: float, dialect: str, only: list[int] | None = None):
    """Return {query number: SQL in the given dialect}. ClickBench queries count from 1."""
    wanted = sorted(set(only)) if only else range(1, COUNTS[benchmark] + 1)
    if unknown := [n for n in wanted if not 1 <= n <= COUNTS[benchmark]]:
        raise ValueError(f"{benchmark} has queries 1 to {COUNTS[benchmark]}, not {unknown}")
    source, version = SOURCES[benchmark], CLICKBENCH if benchmark == "clickbench" else DUCKDB
    cache = home() / "queries" / benchmark / version

    if benchmark == "clickbench":
        lines = download(source, cache / "queries.sql").read_text().splitlines()
        original = {n: lines[n - 1] for n in wanted}
    else:
        prefix = "q" if benchmark == "tpch" else ""
        names = {n: f"{prefix}{n:02}.sql" for n in wanted}
        original = {
            n: download(f"{source}/{name}", cache / name).read_text() for n, name in names.items()
        }
    if benchmark == "tpch" and 11 in original:
        # The TPC-H spec defines this fraction as 0.0001 / scale. Upstream fixes it for scale 1.
        original[11] = original[11].replace("0.0001000000", f"{0.0001 / scale:.10f}")

    return {n: _translate(sql.strip().rstrip(";"), dialect) for n, sql in original.items()}


def _translate(sql: str, dialect: str) -> str:
    if dialect == "duckdb":
        return sql
    # SQLGlot leaves two things as they are: STRLEN, which counts bytes, and \1, the first group
    # of a regular expression, which Spark writes as $1.
    sql = sql.replace("STRLEN(", "OCTET_LENGTH(")
    if dialect == "spark":
        sql = sql.replace(r"'\1'", "'$1'")
    return sqlglot.transpile(sql, read="duckdb", write=dialect)[0]
