import json
import os
import platform as machine
from collections.abc import Callable
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from . import queries
from .datagen import generate
from .engines import ENGINES
from .paths import home


def run(
    platform: str,
    benchmark: str,
    scale: float = 1,
    format: str = "parquet",
    only: list[int] | None = None,
    iterations: int = 3,
    on_query: Callable[[dict], None] | None = None,
) -> dict:
    """Run a benchmark, save the result as JSON and return it.

    Data generation and table registration are not part of the query times. A query that fails is
    recorded with its error and the run goes on.
    """
    if platform not in ENGINES:
        raise ValueError(f"Unknown platform {platform!r}, choose from {', '.join(ENGINES)}")
    if iterations < 1:
        raise ValueError("Iterations must be at least 1")

    tables = generate(benchmark, scale, format)
    statements = queries.load(benchmark, scale, ENGINES[platform].dialect, only)
    engine = ENGINES[platform]()
    try:
        for name, location in tables.items():
            engine.register(name, location, format)
        measured = []
        for number, sql in statements.items():
            measured.append(_measure(engine, number, sql, iterations))
            if on_query:
                on_query(measured[-1])
    finally:
        engine.close()

    now = datetime.now(timezone.utc)
    result = {
        "id": f"{platform}-{benchmark}-sf{scale:g}-{format}-{now:%Y%m%dT%H%M%S}-{uuid4().hex[:4]}",
        "platform": platform,
        "engine_version": engine.version,
        "benchmark": benchmark,
        "scale": scale,
        "format": format,
        "iterations": iterations,
        "finished_at": now.isoformat(timespec="seconds"),
        "murebench_version": version("murebench"),
        "machine": {"system": machine.platform(), "cpus": os.cpu_count()},
        "total_seconds": sum(q["seconds"] for q in measured if q["error"] is None),
        "failed": sum(q["error"] is not None for q in measured),
        "queries": measured,
    }
    path = home() / "results" / f"{result['id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2))
    return result


def _measure(engine, number: int, sql: str, iterations: int) -> dict:
    times, rows, error = [], None, None
    try:
        for _ in range(iterations):
            start = perf_counter()
            rows = engine.query(sql)
            times.append(perf_counter() - start)
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    seconds = median(times) if error is None else None
    return {"query": number, "seconds": seconds, "times": times, "rows": rows, "error": error}


def load_result(run_id: str) -> dict:
    """Load a result by its file path, its id or the start of its id."""
    if Path(run_id).is_file():
        return json.loads(Path(run_id).read_text())
    matches = [p for p in (home() / "results").glob("*.json") if p.stem.startswith(run_id)]
    if len(matches) != 1:
        names = "".join(f"\n  {p.stem}" for p in sorted(matches))
        raise ValueError(f"{len(matches)} results match {run_id!r}{names}")
    return json.loads(matches[0].read_text())


def compare(first: dict, second: dict) -> dict:
    """Compare two results. The totals only cover queries that both runs finished."""
    for key in ("benchmark", "scale"):
        if first[key] != second[key]:
            raise ValueError(f"The runs have a different {key}: {first[key]} and {second[key]}")
    others = {q["query"]: q for q in second["queries"]}
    pairs = [(q, others[q["query"]]) for q in first["queries"] if q["query"] in others]
    both = [(a, b) for a, b in pairs if a["error"] is None and b["error"] is None]
    return {
        "queries": [
            {
                "query": a["query"],
                "seconds": [a["seconds"], b["seconds"]],
                "same_rows": a["rows"] == b["rows"] if (a, b) in both else None,
            }
            for a, b in pairs
        ],
        "compared": len(both),
        "total_seconds": [sum(q["seconds"] for q in side) for side in zip(*both, strict=True)]
        or [0, 0],
    }
