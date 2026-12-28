from dataclasses import dataclass

from .results import QueryResult, RunResult


@dataclass
class QueryComparison:
    query: int
    first: float | None
    second: float | None
    same_rows: bool | None  # None if the query failed in either run


@dataclass
class Comparison:
    queries: list[QueryComparison]
    compared: int  # queries that both runs finished, the only ones in the totals
    first_total: float
    second_total: float


def compare(first: RunResult, second: RunResult) -> Comparison:
    if first.benchmark != second.benchmark:
        raise ValueError(f"The runs differ in benchmark: {first.benchmark}, {second.benchmark}")
    if first.scale != second.scale:
        raise ValueError(f"The runs differ in scale: {first.scale:g}, {second.scale:g}")

    others = {q.query: q for q in second.queries}
    queries = [_compare_query(q, others[q.query]) for q in first.queries if q.query in others]
    finished = [q for q in queries if q.same_rows is not None]
    return Comparison(
        queries=queries,
        compared=len(finished),
        first_total=sum(q.first for q in finished),
        second_total=sum(q.second for q in finished),
    )


def _compare_query(a: QueryResult, b: QueryResult) -> QueryComparison:
    finished = a.error is None and b.error is None
    return QueryComparison(a.query, a.seconds, b.seconds, a.rows == b.rows if finished else None)
