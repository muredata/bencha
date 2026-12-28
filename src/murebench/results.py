import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from pyarrow import fs

from . import storage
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
    engine_settings: dict = field(default_factory=dict)  # missing in older results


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


def open_folder(output: str | Path | None = None) -> tuple[fs.FileSystem, str]:
    """Create the folder that results go to, so that a bad one fails before a long run."""
    filesystem, folder = _filesystem(output or _default())
    filesystem.create_dir(folder)
    return filesystem, folder


def save(result: RunResult, filesystem: fs.FileSystem, folder: str) -> None:
    with filesystem.open_output_stream(f"{folder}/{result.id}.json") as file:
        file.write(json.dumps(asdict(result), indent=2).encode())


def load_result(name: str | Path) -> RunResult:
    """Load a result by its id, its path or URL, or the start of any of them."""
    name = str(name)
    filesystem, path = _filesystem(name)
    if not filesystem.get_file_info(path).is_file:
        folder, slash, start = name.rpartition("/")
        saved = saved_results(folder + slash or None)
        matches = [m for m in saved if m.rpartition("/")[2].startswith(start)]
        if len(matches) != 1:
            names = "".join(f"\n  {m}" for m in matches)
            raise ValueError(f"{len(matches)} results match {name!r}{names}")
        filesystem, path = _filesystem(matches[0])
    with filesystem.open_input_stream(path) as file:
        content = file.read()
    try:
        data = json.loads(content)
        data["queries"] = [QueryResult(**query) for query in data["queries"]]
        return RunResult(**data)
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(f"{name} is not a murebench result") from error


def saved_results(output: str | Path | None = None) -> list[str]:
    """Return the paths or URLs of the saved results, oldest first."""
    location = str(output or _default())
    filesystem, folder = _filesystem(location)
    # Nothing is saved in the default folder before the first run, but a given one must exist.
    files = filesystem.get_file_info(fs.FileSelector(folder, allow_not_found=output is None))
    files = [f for f in files if f.is_file and f.extension == "json"]
    return [join(location, f.base_name) for f in sorted(files, key=lambda f: (f.mtime, f.path))]


def join(location: str | Path, name: str) -> str:
    """Add a file name to a folder. A URL can end in options, such as ?region=eu-west-1."""
    folder, mark, options = str(location), "", ""
    if _is_url(location):
        folder, mark, options = folder.partition("?")
    return f"{folder.rstrip('/')}/{name}{mark}{options}"


def _default() -> Path:
    return home() / "results"


def _is_url(location: str | Path) -> bool:
    # Two letters or more, because C:/ is a Windows drive.
    return re.match(r"[A-Za-z][A-Za-z0-9+.-]+:/", str(location)) is not None


def _filesystem(location: str | Path) -> tuple[fs.FileSystem, str]:
    if str(location).startswith("abfss://"):
        # The Azure support of PyArrow can't reach OneLake.
        files = storage.filesystem(str(location))
        return fs.PyFileSystem(fs.FSSpecHandler(files)), files._strip_protocol(str(location))
    if _is_url(location):
        filesystem, path = fs.FileSystem.from_uri(str(location))
        return filesystem, path.rstrip("/")
    return fs.LocalFileSystem(), Path(location).expanduser().resolve().as_posix()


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
