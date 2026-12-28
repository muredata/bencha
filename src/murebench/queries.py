import sqlglot

from .benchmarks import BENCHMARKS


def load(benchmark: str, scale: float, dialect: str, only: list[int] | None = None):
    """Return {query number: SQL in the given dialect}."""
    source = BENCHMARKS[benchmark]()
    numbers = sorted(set(only)) if only else list(range(1, source.query_count + 1))
    if unknown := [n for n in numbers if not 1 <= n <= source.query_count]:
        raise ValueError(f"{benchmark} has queries 1 to {source.query_count}, not {unknown}")
    originals = source.queries(numbers, scale)
    return {n: _translate(sql.strip().rstrip(";"), dialect) for n, sql in originals.items()}


def _translate(sql: str, dialect: str) -> str:
    if dialect == "duckdb":
        return sql
    # SQLGlot leaves two things as they are: STRLEN, which counts bytes, and \1, the first group
    # of a regular expression, which Spark writes as $1.
    sql = sql.replace("STRLEN(", "OCTET_LENGTH(")
    if dialect == "spark":
        sql = sql.replace(r"'\1'", "'$1'")
    return sqlglot.transpile(sql, read="duckdb", write=dialect)[0]
