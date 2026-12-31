import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .storage import filesystem, home, resolve


@dataclass
class QueryResult:
    query: int
    seconds: float | None  # median of times, or None if the query failed
    times: list[float]
    rows: int | None
    error: str | None
    digest: str | None = None  # of the values. Older results don't have it.
    correct: bool | None = None  # if the values match the reference, or None if not checked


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
    bencha_version: str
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
    # If the answers were to be checked against the reference, or the id of the run used instead.
    validation: bool | str | None = None
    tags: list[str] = field(default_factory=list)  # given by the user, such as a customer
    data: str | None = None  # folder or URL of the tables, without the account or the bucket
    python_version: str | None = None
    java_version: str | None = None  # None for the engines without Java
    cores: int | None = None  # that a query could use, which can be less than the machine has
    drop_cache: bool | None = None  # if the file cache was emptied before the queries


def create_folder(output: str | Path | None = None) -> str:
    """Create the folder that results go to, so that a bad one fails before a long run."""
    folder = resolve(output or _default())
    files = filesystem(folder)
    if folder.startswith("s3://"):
        # Otherwise mkdir would create a bucket that is missing, such as a misspelled one.
        bucket = urlsplit(folder).netloc
        try:
            files.info(bucket)  # Not exists, which also says no without credentials.
        except FileNotFoundError as error:
            raise ValueError(f"There is no bucket {bucket}") from error
    if not files.isdir(folder):
        files.mkdir(folder)
    return folder


def save(result: RunResult, folder: str) -> None:
    content = json.dumps(asdict(result), indent=2).encode()
    filesystem(folder).pipe_file(f"{folder}/{result.id}.json", content)


def load_result(name: str | Path) -> RunResult:
    """Load a result by its id, its path or URL, or the start of any of them."""
    name = str(name)
    path = resolve(name)
    files = filesystem(path)
    if not files.isfile(path):
        folder, slash, start = name.rpartition("/")
        saved = saved_results(folder + slash or None)
        matches = [m for m in saved if m.rpartition("/")[2].startswith(start)]
        if len(matches) != 1:
            names = "".join(f"\n  {m}" for m in matches)
            raise ValueError(f"{len(matches)} results match {name!r}{names}")
        path = resolve(matches[0])
        files = filesystem(path)
    content = files.cat_file(path)
    try:
        data = json.loads(content)
        if "murebench_version" in data:  # from before the rename
            data["bencha_version"] = data.pop("murebench_version")
        data["queries"] = [QueryResult(**query) for query in data["queries"]]
        return RunResult(**data)
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(f"{name} is not a Bencha result") from error


def is_folder(name: str) -> bool:
    path = resolve(name)
    # A result never needs the question, which is a request to the storage for a URL.
    return not path.endswith(".json") and filesystem(path).isdir(path)


def saved_results(output: str | Path | None = None) -> list[str]:
    """Return the paths or URLs of the saved results, oldest first."""
    folder = resolve(output or _default())
    files = filesystem(folder)
    # Nothing is saved in the default folder before the first run, but a given one must exist.
    if output is None and not files.exists(folder):
        return []
    found = [f for f in files.ls(folder, detail=True) if f["name"].endswith(".json")]
    found.sort(key=lambda f: (f.get("mtime", 0), f["name"]))
    location = str(output or folder).rstrip("/")
    return [f"{location}/{f['name'].rpartition('/')[2]}" for f in found]


def _default() -> Path:
    return home() / "results"
