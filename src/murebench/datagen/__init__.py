"""Benchmark data. To add a benchmark, subclass DataGenerator and list it here."""

import json
import os
import shutil
import warnings
from collections.abc import Callable
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from ..paths import home
from ..storage import check_lakehouse, filesystem, is_url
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
    The default is a folder per benchmark, scale and layout in the murebench home.

    For TPC-H and TPC-DS, row_group_mb is the size of the Parquet row groups before compression
    (default 128). files is the number of files per table, though small tables can get fewer. The
    default, auto, splits each table into files of about 128 MB. compression is snappy
    (default) or zstd.
    """
    scale = resolve_scale(benchmark, scale)
    layout = resolve_layout(benchmark, row_group_mb, files, compression)
    if format not in FORMATS:
        raise ValueError(f"Unknown format {format!r}, choose from {', '.join(FORMATS)}")
    create = partial(GENERATORS[benchmark]().create, scale=scale, **layout)

    if data is None:
        root = _default_folder(benchmark, scale, layout, create)
    else:
        root = _location(data)
        _fill(root, create, {"benchmark": benchmark, "scale": scale, **layout})

    entries = filesystem(root).ls(root, detail=True)
    folders = [e["name"].rstrip("/") for e in entries if e["type"] == "directory"]
    names = sorted(folder.rpartition("/")[2] for folder in folders)
    tables = {name: f"{root}/{name}" for name in names if name[0] != "_"}
    if format == "delta":
        add_delta(tables)
    if format == "iceberg":
        return add_iceberg(root, tables)
    return tables


def _default_folder(
    benchmark: str, scale: float, layout: dict[str, int | str], create: Callable[[Path], None]
) -> str:
    """Return the folder in the murebench home. Create it with the data if it is missing."""
    name = f"sf{scale:g}" + "".join(f"-{option}-{value}" for option, value in layout.items())
    root = home() / "data" / benchmark / name
    if not root.exists():
        # Build next to the final directory, so an interrupted run never looks complete.
        building = root.with_name(root.name + ".building")
        shutil.rmtree(building, ignore_errors=True)
        building.mkdir(parents=True)
        create(building)
        building.replace(root)
    return str(root)


def _location(data: str | Path) -> str:
    """Return the place that the user chose as a URL or an absolute path."""
    location = str(data).rstrip("/")
    if is_url(location):
        return location
    if "://" in location:
        raise ValueError(f"The data must go to a folder, s3:// or abfss://, not {data}")
    check_lakehouse(location)
    # Keep symbolic links, because the real path of a mount can change between sessions.
    return os.path.abspath(os.path.expanduser(data))


def _fill(root: str, create: Callable[[Path], None], content: dict) -> None:
    """Create the data in a place that the user chose. Refuse one that has anything else."""
    files = filesystem(root)
    marker = f"{root}/_murebench.json"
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
        with TemporaryDirectory() as folder:
            create(Path(folder))
            files.put(f"{folder}/", f"{root}/", recursive=True)
    else:
        Path(root).mkdir(parents=True, exist_ok=True)
        create(Path(root))
    # Written last, so an interrupted run never looks complete.
    files.pipe_file(marker, json.dumps(content).encode())
