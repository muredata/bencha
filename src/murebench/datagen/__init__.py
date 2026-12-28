"""Benchmark data. To add a benchmark, subclass DataGenerator and list it here."""

import json
import os
import shutil
from pathlib import Path

from ..paths import home
from .base import DataGenerator
from .clickbench import ClickBenchGenerator
from .formats import FORMATS, add_delta, add_iceberg
from .tpc import TPCDSGenerator, TPCHGenerator

GENERATORS: dict[str, type[DataGenerator]] = {
    "tpch": TPCHGenerator,
    "tpcds": TPCDSGenerator,
    "clickbench": ClickBenchGenerator,
}


def generate(
    benchmark: str, scale: float = 1, format: str = "parquet", data: str | Path | None = None
) -> dict[str, str]:
    """Create the data if it is missing. Return {table: location} for the format.

    The tables go to data, a local or mounted folder that gets one folder per table. The default
    is a folder per benchmark and scale in the murebench home.
    """
    if benchmark not in GENERATORS:
        raise ValueError(f"Unknown benchmark {benchmark!r}, choose from {', '.join(GENERATORS)}")
    if format not in FORMATS:
        raise ValueError(f"Unknown format {format!r}, choose from {', '.join(FORMATS)}")
    generator = GENERATORS[benchmark]()
    generator.check_scale(scale)

    if data is None:
        root = home() / "data" / benchmark / f"sf{scale:g}"
        if not root.exists():
            # Build next to the final directory, so an interrupted run never looks complete.
            building = root.with_name(root.name + ".building")
            shutil.rmtree(building, ignore_errors=True)
            building.mkdir(parents=True)
            generator.create(building, scale)
            building.replace(root)
    else:
        if "://" in str(data):
            raise ValueError(f"The data must go to a local or mounted folder, not {data}")
        # Keep symbolic links, because the real path of a mount can change between sessions.
        root = Path(os.path.abspath(Path(data).expanduser()))
        _fill(root, generator, {"benchmark": benchmark, "scale": scale})

    tables = {p.name: p for p in sorted(root.iterdir()) if p.is_dir() and p.name[0] != "_"}
    if format == "delta":
        add_delta(tables)
    if format == "iceberg":
        return add_iceberg(root, tables)
    return {name: str(path) for name, path in tables.items()}


def _fill(root: Path, generator: DataGenerator, content: dict) -> None:
    """Create the data in a folder that the user chose. Refuse one that has anything else."""
    marker = root / "_murebench.json"
    if marker.exists():
        if (found := json.loads(marker.read_text())) != content:
            raise ValueError(f"{root} already has other data: {found}")
        return
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise ValueError(f"{root} has other files, or data that was not finished")
    generator.create(root, content["scale"])
    # Written last, so an interrupted run never looks complete.
    marker.write_text(json.dumps(content))
