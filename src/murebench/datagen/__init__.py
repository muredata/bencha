"""Benchmark data. To add a benchmark, write a create function and list it here.

A create function writes one directory of Parquet files per table.
"""

import shutil

from ..paths import home
from . import clickbench, tpc
from .formats import FORMATS, add_delta, add_iceberg

GENERATORS = {
    "tpch": tpc.create_tpch,
    "tpcds": tpc.create_tpcds,
    "clickbench": clickbench.create,
}


def generate(benchmark: str, scale: float = 1, format: str = "parquet") -> dict[str, str]:
    """Create the data if it is missing. Return {table: location} for the format."""
    if benchmark not in GENERATORS:
        raise ValueError(f"Unknown benchmark {benchmark!r}, choose from {', '.join(GENERATORS)}")
    if format not in FORMATS:
        raise ValueError(f"Unknown format {format!r}, choose from {', '.join(FORMATS)}")
    if scale <= 0:
        raise ValueError("Scale must be above 0")

    root = home() / "data" / benchmark / f"sf{scale:g}"
    if not root.exists():
        # Build next to the final directory, so an interrupted run never looks complete.
        building = root.with_name(root.name + ".building")
        shutil.rmtree(building, ignore_errors=True)
        building.mkdir(parents=True)
        GENERATORS[benchmark](building, scale)
        building.replace(root)

    tables = {p.name: p for p in sorted(root.iterdir()) if p.is_dir() and p.name[0] != "_"}
    if format == "delta":
        add_delta(tables)
    if format == "iceberg":
        return add_iceberg(root, tables)
    return {name: str(path) for name, path in tables.items()}
