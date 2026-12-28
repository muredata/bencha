"""Benchmark data. To add a benchmark, subclass DataGenerator and list it here."""

import json
import os
import shutil
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory

from ..paths import home
from ..storage import filesystem, is_url
from .base import DataGenerator
from .clickbench import ClickBenchGenerator
from .formats import FORMATS, add_delta, add_iceberg
from .tpc import TPCDSGenerator, TPCHGenerator

GENERATORS: dict[str, type[DataGenerator]] = {
    "tpch": TPCHGenerator,
    "tpcds": TPCDSGenerator,
    "clickbench": ClickBenchGenerator,
}


def resolve_scale(benchmark: str, scale: float) -> float:
    """Return the scale to use: the given one, or 1 if the benchmark has only one size."""
    if benchmark not in GENERATORS:
        raise ValueError(f"Unknown benchmark {benchmark!r}, choose from {', '.join(GENERATORS)}")
    if not GENERATORS[benchmark].has_scale:
        if scale != 1:
            message = f"{benchmark} has no scale. Ignoring {scale:g} and using the full dataset."
            warnings.warn(message, stacklevel=3)  # Points at the caller of run or generate.
        return 1
    if scale <= 0:
        raise ValueError("Scale must be above 0")
    return scale


def generate(
    benchmark: str, scale: float = 1, format: str = "parquet", data: str | Path | None = None
) -> dict[str, str]:
    """Create the data if it is missing. Return {table: location} for the format.

    The tables go to data, a folder or an s3:// or abfss:// URL that gets one folder per table.
    The default is a folder per benchmark and scale in the murebench home.
    """
    scale = resolve_scale(benchmark, scale)
    if format not in FORMATS:
        raise ValueError(f"Unknown format {format!r}, choose from {', '.join(FORMATS)}")
    generator = GENERATORS[benchmark]()

    if data is None:
        root = _default_folder(benchmark, scale, generator)
    else:
        root = _location(data)
        _fill(root, generator, {"benchmark": benchmark, "scale": scale})

    entries = filesystem(root).ls(root, detail=True)
    folders = [e["name"].rstrip("/") for e in entries if e["type"] == "directory"]
    names = sorted(folder.rpartition("/")[2] for folder in folders)
    tables = {name: f"{root}/{name}" for name in names if name[0] != "_"}
    if format == "delta":
        add_delta(tables)
    if format == "iceberg":
        return add_iceberg(root, tables)
    return tables


def _default_folder(benchmark: str, scale: float, generator: DataGenerator) -> str:
    """Return the folder in the murebench home. Create it with the data if it is missing."""
    root = home() / "data" / benchmark / f"sf{scale:g}"
    if not root.exists():
        # Build next to the final directory, so an interrupted run never looks complete.
        building = root.with_name(root.name + ".building")
        shutil.rmtree(building, ignore_errors=True)
        building.mkdir(parents=True)
        generator.create(building, scale)
        building.replace(root)
    return str(root)


def _location(data: str | Path) -> str:
    """Return the place that the user chose as a URL or an absolute path."""
    location = str(data).rstrip("/")
    if is_url(location):
        return location
    if "://" in location:
        raise ValueError(f"The data must go to a folder, s3:// or abfss://, not {data}")
    # Keep symbolic links, because the real path of a mount can change between sessions.
    return os.path.abspath(os.path.expanduser(data))


def _fill(root: str, generator: DataGenerator, content: dict) -> None:
    """Create the data in a place that the user chose. Refuse one that has anything else."""
    files = filesystem(root)
    marker = f"{root}/_murebench.json"
    if files.exists(marker):
        if (found := json.loads(files.cat_file(marker))) != content:
            raise ValueError(f"{root} already has other data: {found}")
        return
    if files.exists(root) and files.ls(root):
        raise ValueError(f"{root} has other files, or data that was not finished")
    if is_url(root):
        with TemporaryDirectory() as folder:
            generator.create(Path(folder), content["scale"])
            files.put(f"{folder}/", f"{root}/", recursive=True)
    else:
        Path(root).mkdir(parents=True, exist_ok=True)
        generator.create(Path(root), content["scale"])
    # Written last, so an interrupted run never looks complete.
    files.pipe_file(marker, json.dumps(content).encode())
