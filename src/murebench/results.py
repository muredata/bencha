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
    digest: str | None = None  # of the values. Older results don't have it.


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
    # Older results don't have the fields below.
    engine_settings: dict = field(default_factory=dict)
    runtime_version: str | None = None  # of the managed platform, such as Databricks 18.0
    format_version: str | None = None  # of the tables: Iceberg format or Delta protocol
    reader: str | None = None  # library that reads the format, with its version
    row_group_mb: int | None = None  # None for ClickBench, which keeps its original files
    files: int | str | None = None  # per table, or auto
    compression: str | None = None
    config: dict = field(default_factory=dict)  # given by the user, with the secrets hidden


def open_folder(output: str | Path | None = None) -> tuple[fs.FileSystem, str]:
    """Create the folder that results go to, so that a bad one fails before a long run."""
    location = str(output or _default())
    storage.check_lakehouse(location)
    filesystem, folder = _filesystem(location)
    if location.startswith("s3://"):
        # Otherwise create_dir would create a bucket that is missing, such as a misspelled one.
        bucket = folder.partition("/")[0]
        if filesystem.get_file_info(bucket).type == fs.FileType.NotFound:
            raise ValueError(f"There is no bucket {bucket}")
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
    if storage.is_url(str(location)) and "?" not in str(location):
        # PyArrow can't reach OneLake or use aws login. It does take options, such as ?region=.
        files = storage.filesystem(str(location))
        return fs.PyFileSystem(fs.FSSpecHandler(files)), files._strip_protocol(str(location))
    if _is_url(location):
        filesystem, path = fs.FileSystem.from_uri(str(location))
        return filesystem, path.rstrip("/")
    return fs.LocalFileSystem(), Path(location).expanduser().resolve().as_posix()
