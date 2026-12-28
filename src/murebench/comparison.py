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
    versions: dict[str, tuple[str | None, str | None]]  # the ones that differ, by field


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
        versions=_different_versions(first, second),
    )


def _different_versions(a: RunResult, b: RunResult) -> dict[str, tuple[str | None, str | None]]:
    """Compare only the versions of what both runs share, because the others always differ."""
    fields = []
    if a.platform == b.platform:
        fields += ["engine_version", "runtime_version"]
    if a.format == b.format:
        fields += ["format_version"]
    if a.platform == b.platform and a.format == b.format:
        fields += ["reader"]
    pairs = {name: (getattr(a, name), getattr(b, name)) for name in fields}
    return {name: pair for name, pair in pairs.items() if pair[0] != pair[1]}


def _compare_query(a: QueryResult, b: QueryResult) -> QueryComparison:
    finished = a.error is None and b.error is None
    return QueryComparison(a.query, a.seconds, b.seconds, a.rows == b.rows if finished else None)
