import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .paths import home


@dataclass
class QueryResult:
    query: int
    seconds: float | None  # median of times, or None if the query failed
    times: list[float]
    rows: int | None
    error: str | None


@dataclass
class RunResult:
    id: str
    platform: str
    engine_version: str
    benchmark: str
    scale: float
    format: str
    iterations: int
    finished_at: str
    murebench_version: str
    machine: dict
    total_seconds: float  # without the failed queries
    failed: int
    queries: list[QueryResult]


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


def save(result: RunResult) -> None:
    path = home() / "results" / f"{result.id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(result), indent=2))


def load_result(run_id: str) -> RunResult:
    """Load a result by its file path, its id or the start of its id."""
    path = Path(run_id)
    if not path.is_file():
        matches = [p for p in saved_results() if p.stem.startswith(run_id)]
        if len(matches) != 1:
            names = "".join(f"\n  {p.stem}" for p in matches)
            raise ValueError(f"{len(matches)} results match {run_id!r}{names}")
        path = matches[0]
    data = json.loads(path.read_text())
    data["queries"] = [QueryResult(**query) for query in data["queries"]]
    return RunResult(**data)


def saved_results() -> list[Path]:
    """Return the saved result files, oldest first."""
    return sorted((home() / "results").glob("*.json"), key=lambda p: p.stat().st_mtime)


def compare(first: RunResult, second: RunResult) -> Comparison:
    if first.benchmark != second.benchmark:
        raise ValueError(f"The runs differ in benchmark: {first.benchmark}, {second.benchmark}")
    if first.scale != second.scale:
        raise ValueError(f"The runs differ in scale: {first.scale:g}, {second.scale:g}")

    others = {q.query: q for q in second.queries}
    pairs = [(q, others[q.query]) for q in first.queries if q.query in others]
    finished = [(a, b) for a, b in pairs if a.error is None and b.error is None]
    return Comparison(
        queries=[
            QueryComparison(
                a.query, a.seconds, b.seconds, a.rows == b.rows if (a, b) in finished else None
            )
            for a, b in pairs
        ],
        compared=len(finished),
        first_total=sum(a.seconds for a, _ in finished),
        second_total=sum(b.seconds for _, b in finished),
    )
