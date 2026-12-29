from collections import Counter, defaultdict
from dataclasses import dataclass

from .results import QueryResult, RunResult

# The fields that differ for a reason, with what two runs must share to compare them.
VERSIONS = {
    "engine_version": ["platform"],
    "runtime_version": ["platform"],
    "format_version": ["format"],
    "reader": ["platform", "format"],
    "row_group_mb": [],
    "files": [],
    "compression": [],
}


# Below, a run is its position in the arguments of compare, from 0.
@dataclass
class QueryComparison:
    query: int
    seconds: list[float | None]  # by run, None if the query failed
    same_rows: bool | None  # in the runs that finished, None if fewer than two did
    same_values: bool | None  # None also if a run is from before the digests
    other_rows: list[int]  # runs with another row count than most
    other_values: list[int]  # runs with the row count of most, but other values

    @property
    def finished(self) -> bool:
        return None not in self.seconds

    @property
    def first(self) -> float | None:
        return self.seconds[0]

    @property
    def second(self) -> float | None:
        return self.seconds[1]


@dataclass
class Comparison:
    queries: list[QueryComparison]
    compared: int  # queries that all runs finished, the only ones in the totals
    totals: list[float]  # by run
    version_runs: dict[str, dict[int, object]]  # the versions and data layout that differ, by run
    config_runs: dict[str, dict[int, object]]  # the settings that differ, None if not given

    @property
    def first_total(self) -> float:
        return self.totals[0]

    @property
    def second_total(self) -> float:
        return self.totals[1]

    @property
    def versions(self) -> dict[str, tuple]:
        return {name: tuple(values.values()) for name, values in self.version_runs.items()}

    @property
    def config(self) -> dict[str, tuple]:
        return {name: tuple(values.values()) for name, values in self.config_runs.items()}


def compare(first: RunResult, second: RunResult, *others: RunResult) -> Comparison:
    runs = [first, second, *others]
    for name, form in (("benchmark", "{}"), ("scale", "{:g}")):
        values = dict.fromkeys(form.format(getattr(run, name)) for run in runs)
        if len(values) > 1:
            raise ValueError(f"The runs differ in {name}: {', '.join(values)}")

    answers = [{q.query: q for q in run.queries} for run in runs]
    shared = [n for n in answers[0] if all(n in run for run in answers)]
    queries = [_compare_query(n, [run[n] for run in answers]) for n in shared]
    finished = [q.seconds for q in queries if q.finished]
    settings = dict.fromkeys(name for run in runs for name in run.config)
    return Comparison(
        queries=queries,
        compared=len(finished),
        totals=[sum(seconds[i] for seconds in finished) for i in range(len(runs))],
        version_runs=_different_versions(runs),
        config_runs=_only_different(
            {name: {i: run.config.get(name) for i, run in enumerate(runs)} for name in settings}
        ),
    )


def _different_versions(runs: list[RunResult]) -> dict[str, dict]:
    """Compare only the versions of what the runs share, because the others always differ."""
    found = {}
    for name, shared in VERSIONS.items():
        groups = defaultdict(dict)
        for i, run in enumerate(runs):
            groups[tuple(getattr(run, field) for field in shared)][i] = getattr(run, name)
        different = _only_different(groups).values()
        if different:
            found[name] = {i: value for group in different for i, value in group.items()}
    return found


def _only_different(groups: dict) -> dict:
    return {name: values for name, values in groups.items() if len(set(values.values())) > 1}


def _compare_query(query: int, results: list[QueryResult]) -> QueryComparison:
    finished = {i: q for i, q in enumerate(results) if q.error is None}
    rows = {i: q.rows for i, q in finished.items()}
    digests = {i: q.digest for i, q in finished.items() if q.digest}
    same_rows = same_values = None
    if len(finished) > 1:
        same_rows = len(set(rows.values())) == 1
        if len(set(digests.values())) > 1:
            same_values = False
        elif len(digests) == len(finished):
            same_values = True
    other_rows = _unlike_most(rows)
    other_values = _unlike_most({i: d for i, d in digests.items() if i not in other_rows})
    seconds = [q.seconds if q.error is None else None for q in results]
    return QueryComparison(query, seconds, same_rows, same_values, other_rows, other_values)


def _unlike_most(values: dict) -> list[int]:
    """Return the runs without the most common value, which is the earliest one in a tie."""
    most = Counter(values.values()).most_common(1)
    return [i for i, value in values.items() if value != most[0][0]]
