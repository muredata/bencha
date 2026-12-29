from dataclasses import dataclass

from .results import QueryResult, RunResult


@dataclass
class QueryComparison:
    query: int
    first: float | None
    second: float | None
    same_rows: bool | None  # None if the query failed in either run
    same_values: bool | None  # None also if either run is from before the digests


@dataclass
class Comparison:
    queries: list[QueryComparison]
    compared: int  # queries that both runs finished, the only ones in the totals
    first_total: float
    second_total: float
    versions: dict[str, tuple]  # the versions and data layout that differ, by field
    config: dict[str, tuple]  # the settings that differ, by name, or None if not given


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
        config=_different(first.config, second.config),
    )


def _different_versions(a: RunResult, b: RunResult) -> dict[str, tuple]:
    """Compare only the versions of what both runs share, because the others always differ."""
    same_platform, same_format = a.platform == b.platform, a.format == b.format
    shared = {
        "engine_version": same_platform,
        "runtime_version": same_platform,
        "format_version": same_format,
        "reader": same_platform and same_format,
        "row_group_mb": True,
        "files": True,
        "compression": True,
    }
    names = [name for name in shared if shared[name]]
    return _different(*({name: getattr(run, name) for name in names} for run in (a, b)))


def _different(a: dict, b: dict) -> dict[str, tuple]:
    pairs = {name: (a.get(name), b.get(name)) for name in a | b}
    return {name: pair for name, pair in pairs.items() if pair[0] != pair[1]}


def _compare_query(a: QueryResult, b: QueryResult) -> QueryComparison:
    finished = a.error is None and b.error is None
    same_rows = a.rows == b.rows if finished else None
    same_values = a.digest == b.digest if finished and a.digest and b.digest else None
    return QueryComparison(a.query, a.seconds, b.seconds, same_rows, same_values)
