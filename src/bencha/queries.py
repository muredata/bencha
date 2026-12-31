from collections import Counter
from decimal import Decimal

import sqlglot
from sqlglot import exp

from .benchmarks import BENCHMARKS


def load(
    benchmark: str, scale: float, dialect: str, only: list[int] | None = None
) -> dict[int, list[str]]:
    """Return {query number: its statements in the given dialect}."""
    source = BENCHMARKS[benchmark]()
    originals = source.queries(source.select(only), scale)
    # ClickHouse averages 64-bit integers with a 64-bit sum, and the UserID of ClickBench overflows
    # it without an error. TPC has decimals instead, and their average is exact as it is.
    wide = dialect == "clickhouse" and benchmark == "clickbench"
    return {
        n: [_translate(part.strip(), dialect, wide) for part in sql.split(";") if part.strip()]
        for n, sql in originals.items()
    }


def _translate(sql: str, dialect: str, wide_averages: bool = False) -> str:
    if dialect == "duckdb":
        return sql
    # SQLGlot leaves two things as they are: STRLEN, which counts bytes, and \1, the first group
    # of a regular expression, which Spark writes as $1.
    sql = sql.replace("STRLEN(", "OCTET_LENGTH(")
    if dialect == "spark":
        sql = sql.replace(r"'\1'", "'$1'")
    tree = sqlglot.parse_one(sql, read="duckdb")
    if dialect == "spark":
        _keep_meaning_in_java(tree)
    if dialect == "clickhouse":
        _keep_meaning_in_clickhouse(tree)
    if wide_averages:
        for average in tree.find_all(exp.Avg):
            average.set("this", exp.cast(average.this, "double"))
    return tree.sql(dialect=dialect)


def _keep_meaning_in_java(tree: exp.Expression) -> None:
    """Make the regular expressions of Java match the same texts as those of the other engines.

    In Java a dot doesn't match a carriage return, and $ also matches before a line break at the
    end. A few addresses in ClickBench have them, which changes the groups of query 29.
    """
    for replace in tree.find_all(exp.RegexpReplace):
        pattern = replace.expression.name
        if pattern.endswith(".*$"):
            pattern = pattern.removesuffix(".*$") + r"[^\n]*\z"
            replace.set("expression", exp.Literal.string(pattern))


def _keep_meaning_in_clickhouse(tree: exp.Expression) -> None:
    """Change what ClickHouse accepts but understands in another way than standard SQL."""
    # Its decimal numbers in a query are floats: 0.06 + 0.01 is a bit less than 0.07, and 0.0
    # doesn't mix with decimal columns.
    for sum_ in list(tree.find_all(exp.Add, exp.Sub)):
        if _is_number(sum_.this) and _is_number(sum_.expression):
            left, right = Decimal(sum_.this.name), Decimal(sum_.expression.name)
            total = left + right if isinstance(sum_, exp.Add) else left - right
            if total >= 0:
                sum_.replace(exp.Literal.number(str(total)))
    for number in list(tree.find_all(exp.Literal)):
        if _is_number(number) and "." in number.name and Decimal(number.name) == 0:
            number.replace(exp.Literal.number(0))

    # The quotient of two decimals only keeps the decimals of the first one.
    for division in tree.find_all(exp.Div):
        division.set("this", exp.cast(division.this.unnest(), "double"))

    # The deviation of a single row is not a number, instead of NULL.
    for deviation in list(tree.find_all(exp.StddevSamp)):
        missing = exp.Anonymous(this="isNaN", expressions=[deviation.copy()])
        deviation.replace(exp.If(this=missing, true=exp.null(), false=deviation.copy()))

    # In its regular expressions a dot also matches a line break.
    for replace in tree.find_all(exp.RegexpReplace):
        pattern = replace.expression
        replace.set("expression", exp.Literal.string(f"(?-s){pattern.name}"))

    for select in tree.find_all(exp.Select):
        # In a join, it can name the column t.a "t.a" instead of "a".
        names = Counter(column.alias_or_name for column in select.expressions)
        for column in select.expressions:
            if isinstance(column, exp.Column) and column.table and names[column.name] == 1:
                column.replace(exp.alias_(column.copy(), column.name))
        # In sum(a) AS a, b + sum(a), it reads the last a as the alias. A table name prevents it.
        source = select.args.get("from_") or select.args.get("from")
        if source and source.this.alias_or_name and not select.args.get("joins"):
            aliases = {c.alias for c in select.expressions if isinstance(c, exp.Alias)}
            for column in select.expressions:
                for total in column.find_all(exp.AggFunc):
                    for used in total.find_all(exp.Column):
                        if used.name in aliases and not used.table:
                            used.set("table", exp.to_identifier(source.this.alias_or_name))


def _is_number(node: exp.Expression) -> bool:
    return isinstance(node, exp.Literal) and not node.is_string
