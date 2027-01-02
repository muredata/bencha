import platform as python
import warnings
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from . import machine, reference
from .config import hide_location, hide_secrets, load_config
from .datagen import generate, locate, resolve_layout, resolve_scale
from .datagen.formats import format_version
from .digest import digest
from .engines import ENGINES, Engine
from .results import QueryResult, RunResult, create_folder, load_result, save


def run(
    platform: str,
    benchmark: str,
    scale: float = 1,
    format: str = "parquet",
    only: list[int] | None = None,
    iterations: int = 3,
    on_query: Callable[[QueryResult], None] | None = None,
    output: str | Path | None = None,
    data: str | Path | None = None,
    row_group_mb: int | None = None,
    files: int | str | None = None,
    compression: str | None = None,
    config: dict | str | Path | None = None,
    validation: bool | str | Path = True,
    tags: str | list[str] | None = None,
    drop_cache: bool = False,
) -> RunResult:
    """Run a benchmark, save the result as JSON and return it.

    The JSON goes to output, a folder or a URL such as s3://bucket/results. The default is the
    results folder in the Bencha home.

    The tables are read from data, a folder or an s3:// or abfss:// URL, and created there if it is
    empty. The default is a folder in the Bencha home. See generate for row_group_mb, files
    and compression.

    The config has settings of the engine by name, such as {"threads": 4} for DuckDB. It can also be
    the path or URL of a JSON file. The result keeps it, without the values that look like secrets.

    The answers of the last iteration are checked against the reference, which there is for
    scale 1, and for TPC-H and TPC-DS also at 10 and 100.
    With validation=False they are not. It can also be the id, path or URL of another result, to
    check them against the answers of that run at any scale.

    The tags, such as the name of a customer, are only in the JSON, not in the id or file name.

    With drop_cache, the file cache of the system is emptied once, before the first query, so that
    the data comes from the disk. It needs Linux and root, or sudo without a password.

    Data generation and table registration are not part of the query times. A query that fails is
    recorded with its error and the run goes on.
    """
    # These take long to load, and the other commands don't need them. Some engines load PyArrow in
    # their first query, so load it here to keep it out of the times.
    import pyarrow  # noqa: F401

    from . import queries

    if platform not in ENGINES:
        raise ValueError(f"Unknown platform {platform!r}, choose from {', '.join(ENGINES)}")
    if iterations < 1:
        raise ValueError("Iterations must be at least 1")
    if drop_cache:
        if ENGINES[platform].managed:
            raise ValueError(f"{platform} can't drop the file cache of its cluster")
        machine.drop_cache()  # Also here, so that it fails before the data is generated.
    scale = resolve_scale(benchmark, scale)
    layout = resolve_layout(benchmark, row_group_mb, files, compression)
    config = load_config(config)
    folder = create_folder(output)

    if isinstance(validation, bool):
        expected = reference.load(benchmark, scale) if validation else {}
    else:
        other = load_result(validation)
        expected, validation = reference.from_result(other, benchmark, scale), other.id
    statements = queries.load(benchmark, scale, ENGINES[platform].dialect, only)
    # The engine starts first, so that a bad config fails before the data is generated.
    with _closing(ENGINES[platform](config)) as engine:
        tables = generate(benchmark, scale, format, data, **layout)
        # All the tables are made together, so any of them will do.
        table_version = format_version(next(iter(tables.values())), format)
        if drop_cache:
            machine.drop_cache()
        for name, location in tables.items():
            engine.register(name, location, format)
        # Every engine reads Parquet on its own.
        reader = None if format == "parquet" else engine.reader(format)
        measured = []
        for number, parts in statements.items():
            measured.append(_measure(engine, number, parts, iterations, expected.get(number)))
            if on_query:
                on_query(measured[-1])
        cores = _cores(engine)  # At the end, because a cluster can start its workers late.

    now = datetime.now(UTC)
    result = RunResult(
        id=f"{platform}-{benchmark}-sf{scale:g}-{format}-{now:%Y%m%dT%H%M%S}-{uuid4().hex[:4]}",
        platform=platform,
        engine_version=engine.version,
        benchmark=benchmark,
        scale=scale,
        format=format,
        iterations=iterations,
        finished_at=now.isoformat(timespec="seconds"),
        bencha_version=version("bencha"),
        machine=machine.describe(),
        total_seconds=sum(q.seconds for q in measured if q.error is None),
        failed=sum(q.error is not None for q in measured),
        queries=measured,
        engine_settings=engine.settings,
        runtime_version=engine.runtime_version,
        format_version=table_version,
        reader=reader,
        config=hide_secrets(config),
        validation=validation,
        tags=[tags] if isinstance(tags, str) else list(tags or []),
        data=hide_location(locate(benchmark, scale, layout, data)),
        python_version=python.python_version(),
        java_version=engine.java_version,
        cores=cores,
        drop_cache=drop_cache,
        **layout,
    )
    save(result, folder)
    return result


@contextmanager
def _closing(engine: Engine):
    """Close the engine. One that crashed can't close, but its result still counts."""
    try:
        yield engine
    finally:
        try:
            engine.close()
        except Exception as error:
            warnings.warn(f"The engine did not close: {error}", stacklevel=4)


def _cores(engine: Engine) -> int | None:
    """Ask the engine for its cores. One that crashed can't tell, but its result still counts."""
    try:
        return engine.cores
    except Exception:
        return None


def _measure(
    engine, number: int, parts: list[str], iterations: int, expected: str | None
) -> QueryResult:
    times, rows, values, error = [], None, None, None
    try:
        for _ in range(iterations):
            answers = None  # Don't keep two answers in memory.
            start = perf_counter()
            answers = [engine.query(sql) for sql in parts]
            times.append(perf_counter() - start)
            rows = sum(len(answer) for answer in answers)
        values = digest([engine.rows(answer) for answer in answers])
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    seconds = median(times) if error is None else None
    correct = values == expected if values and expected else None
    return QueryResult(number, seconds, times, rows, error, values, correct)
