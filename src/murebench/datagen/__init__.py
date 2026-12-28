"""Benchmark data. To add a benchmark, subclass DataGenerator and list it here."""

import shutil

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


def generate(benchmark: str, scale: float = 1, format: str = "parquet") -> dict[str, str]:
    """Create the data if it is missing. Return {table: location} for the format."""
    if benchmark not in GENERATORS:
        raise ValueError(f"Unknown benchmark {benchmark!r}, choose from {', '.join(GENERATORS)}")
    if format not in FORMATS:
        raise ValueError(f"Unknown format {format!r}, choose from {', '.join(FORMATS)}")
    generator = GENERATORS[benchmark]()
    generator.check_scale(scale)

    root = home() / "data" / benchmark / f"sf{scale:g}"
    if not root.exists():
        # Build next to the final directory, so an interrupted run never looks complete.
        building = root.with_name(root.name + ".building")
        shutil.rmtree(building, ignore_errors=True)
        building.mkdir(parents=True)
        generator.create(building, scale)
        building.replace(root)

    tables = {p.name: p for p in sorted(root.iterdir()) if p.is_dir() and p.name[0] != "_"}
    if format == "delta":
        add_delta(tables)
    if format == "iceberg":
        return add_iceberg(root, tables)
    return {name: str(path) for name, path in tables.items()}
