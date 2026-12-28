import sqlglot

from .benchmarks import BENCHMARKS


def load(
    benchmark: str, scale: float, dialect: str, only: list[int] | None = None
) -> dict[int, list[str]]:
    """Return {query number: its statements in the given dialect}."""
    source = BENCHMARKS[benchmark]()
    originals = source.queries(source.select(only), scale)
    return {
        n: [_translate(part.strip(), dialect) for part in sql.split(";") if part.strip()]
        for n, sql in originals.items()
    }


def _translate(sql: str, dialect: str) -> str:
    if dialect == "duckdb":
        return sql
    # SQLGlot leaves two things as they are: STRLEN, which counts bytes, and \1, the first group
    # of a regular expression, which Spark writes as $1.
    sql = sql.replace("STRLEN(", "OCTET_LENGTH(")
    if dialect == "spark":
        sql = sql.replace(r"'\1'", "'$1'")
    return sqlglot.transpile(sql, read="duckdb", write=dialect)[0]
