"""Benchmark data. To add a benchmark, subclass DataGenerator and list it here."""

import json
import os
import shutil
import sys
import warnings
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Semaphore

from ..storage import filesystem, home, is_url, resolve
from .base import DataGenerator
from .clickbench import ClickBenchGenerator
from .formats import FORMATS, add_delta, add_iceberg
from .tpc import COMPRESSIONS, TPCDSGenerator, TPCHGenerator

GENERATORS: dict[str, type[DataGenerator]] = {
    "tpch": TPCHGenerator,
    "tpcds": TPCDSGenerator,
    "clickbench": ClickBenchGenerator,
}

DEFAULT_LAYOUT = {"row_group_mb": 128, "files": "auto", "compression": "snappy"}
# At a time, when the data goes to cloud storage. Both take memory: s3fs reads whole files, and
# tpcgen-cli needs about 0.5 GB for each.
GENERATE = min(16, os.cpu_count() or 1)
UPLOADS = 12


def resolve_scale(benchmark: str, scale: float) -> float:
    """Return the scale to use: the given one, or 1 if the benchmark has only one size."""
    if benchmark not in GENERATORS:
        raise ValueError(f"Unknown benchmark {benchmark!r}, choose from {', '.join(GENERATORS)}")
    if not GENERATORS[benchmark].has_options:
        if scale != 1:
            message = f"{benchmark} has no scale. Ignoring {scale:g} and using the full dataset."
            warnings.warn(message, stacklevel=3)  # Points at the caller of run or generate.
        return 1
    if scale <= 0:
        raise ValueError("Scale must be above 0")
    return scale


def resolve_layout(
    benchmark: str,
    row_group_mb: int | None,
    files: int | str | None,
    compression: str | None,
) -> dict[str, int | str]:
    """Return the layout of the Parquet files, or nothing if the benchmark has only one."""
    given = {"row_group_mb": row_group_mb, "files": files, "compression": compression}
    given = {name: value for name, value in given.items() if value is not None}
    if not GENERATORS[benchmark].has_options:
        if given:
            message = f"{benchmark} keeps its original files. Ignoring {', '.join(given)}."
            warnings.warn(message, stacklevel=3)  # Points at the caller of run or generate.
        return {}
    layout = DEFAULT_LAYOUT | given
    if layout["compression"] not in COMPRESSIONS:
        choices = ", ".join(COMPRESSIONS)
        raise ValueError(f"Unknown compression {compression!r}, choose from {choices}")
    if layout["row_group_mb"] < 1 or (layout["files"] != "auto" and layout["files"] < 1):
        raise ValueError("Row group size and files must be at least 1")
    return layout


def generate(
    benchmark: str,
    scale: float = 1,
    format: str = "parquet",
    data: str | Path | None = None,
    row_group_mb: int | None = None,
    files: int | str | None = None,
    compression: str | None = None,
) -> dict[str, str]:
    """Create the data if it is missing. Return {table: location} for the format.

    The tables go to data, a folder or an s3:// or abfss:// URL that gets one folder per table.
    The default is a folder per benchmark, scale and layout in the Bencha home.

    For TPC-H and TPC-DS, row_group_mb is the size of the Parquet row groups before compression
    (default 128). files is the number of files per table, though small tables can get fewer. The
    default, auto, splits each table into files of about 128 MB. compression is snappy
    (default) or zstd.
    """
    scale = resolve_scale(benchmark, scale)
    layout = resolve_layout(benchmark, row_group_mb, files, compression)
    if format not in FORMATS:
        raise ValueError(f"Unknown format {format!r}, choose from {', '.join(FORMATS)}")
    generator = GENERATORS[benchmark]()
    create = partial(generator.create, scale=scale, **layout)

    root = locate(benchmark, scale, layout, data)
    if data is None:
        _fill_default(Path(root), create)
    else:
        steps = generator.steps(scale, **layout)
        _fill(root, create, steps, {"benchmark": benchmark, "scale": scale, **layout})

    entries = filesystem(root).ls(root, detail=True)
    folders = [e["name"].rstrip("/") for e in entries if e["type"] == "directory"]
    names = sorted(folder.rpartition("/")[2] for folder in folders)
    tables = {name: f"{root}/{name}" for name in names if name[0] != "_"}
    if format == "delta":
        add_delta(tables)
    if format == "iceberg":
        return add_iceberg(root, tables)
    return tables


def locate(
    benchmark: str, scale: float, layout: dict[str, int | str], data: str | Path | None
) -> str:
    """Return the folder or URL of the tables: the given one, or one in the Bencha home."""
    if data is not None:
        return resolve(data)
    name = f"sf{scale:g}" + "".join(f"-{option}-{value}" for option, value in layout.items())
    return str(home() / "data" / benchmark / name)


def _fill_default(root: Path, create: Callable[[Path], None]) -> None:
    """Create the data in the Bencha home if it is missing."""
    if not root.exists():
        # Build next to the final directory, so an interrupted run never looks complete.
        building = root.with_name(root.name + ".building")
        shutil.rmtree(building, ignore_errors=True)
        building.mkdir(parents=True)
        create(building)
        building.replace(root)


def _fill(
    root: str,
    create: Callable[[Path], None],
    steps: list[Callable[[Path], None]],
    content: dict,
) -> None:
    """Create the data in a place that the user chose. Refuse one that has anything else."""
    files = filesystem(root)
    marker = f"{root}/_bencha.json"
    if not files.exists(marker) and files.exists(f"{root}/_murebench.json"):
        marker = f"{root}/_murebench.json"  # from before the rename
    if files.exists(marker):
        found = json.loads(files.cat_file(marker))
        if "files" in found:
            found.setdefault("compression", "snappy")  # Older data doesn't tell, but it is Snappy.
        if found != content:
            raise ValueError(f"{root} already has other data: {found}, not {content}")
        return
    if files.exists(root) and files.ls(root):
        raise ValueError(f"{root} has other files, or data that was not finished")
    if is_url(root):
        _upload(root, steps)
    else:
        Path(root).mkdir(parents=True, exist_ok=True)
        create(Path(root))
    # Written last, so an interrupted run never looks complete.
    files.pipe_file(marker, json.dumps(content).encode())


def _upload(root: str, steps: list[Callable[[Path], None]]) -> None:
    """Generate, upload and delete the files of each step, several steps at the same time."""
    files = filesystem(root)
    generating, uploading = Semaphore(GENERATE), Semaphore(UPLOADS)

    def run(step: Callable[[Path], None]) -> None:
        with TemporaryDirectory() as folder:
            with generating:
                step(Path(folder))
            with uploading:
                files.put(f"{folder}/", f"{root}/", recursive=True)

    # Each thread keeps one step on disk, so slow uploads can't fill it.
    with ThreadPoolExecutor(GENERATE + UPLOADS) as pool:
        try:
            uploads = as_completed([pool.submit(run, step) for step in steps])
            for number, upload in enumerate(uploads, 1):
                upload.result()
                print(f"Uploaded part {number} of {len(steps)}", file=sys.stderr)
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
