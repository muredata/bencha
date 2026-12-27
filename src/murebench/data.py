"""Benchmark data. Parquet, Delta and Iceberg all share the same Parquet files.

Each table is a directory of Parquet files. Delta and Iceberg only add metadata that points at
those files, so a difference between formats comes from the format and not from the data.
"""

import json
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .paths import download, home

BENCHMARKS = ("tpch", "tpcds", "clickbench")
FORMATS = ("parquet", "delta", "iceberg")

HITS = "https://datasets.clickhouse.com/hits_compatible/athena_partitioned/hits_{}.parquet"
HITS_FILES = 100


def generate(benchmark: str, scale: float = 1, format: str = "parquet") -> dict[str, str]:
    """Create the data if it is missing. Return {table: location} for the format.

    ClickBench has one size, about 100 million rows. A scale below 1 uses that share of its 100
    files.
    """
    if benchmark not in BENCHMARKS:
        raise ValueError(f"Unknown benchmark {benchmark!r}, choose from {', '.join(BENCHMARKS)}")
    if format not in FORMATS:
        raise ValueError(f"Unknown format {format!r}, choose from {', '.join(FORMATS)}")
    if scale <= 0 or (benchmark == "clickbench" and scale > 1):
        raise ValueError("Scale must be above 0, and at most 1 for clickbench")

    root = home() / "data" / benchmark / f"sf{scale:g}"
    if not root.exists():
        # Build next to the final directory, so an interrupted run never looks complete.
        building = root.with_name(root.name + ".building")
        shutil.rmtree(building, ignore_errors=True)
        building.mkdir(parents=True)
        if benchmark == "clickbench":
            _download_hits(building, scale)
        else:
            _generate_tpc(building, benchmark, scale)
        building.replace(root)

    tables = {p.name: p for p in sorted(root.iterdir()) if p.is_dir() and p.name[0] != "_"}
    if format == "delta":
        _add_delta(tables)
    if format == "iceberg":
        return _add_iceberg(root, tables)
    return {name: str(path) for name, path in tables.items()}


def _generate_tpc(root: Path, benchmark: str, scale: float) -> None:
    program = shutil.which("tpcgen-cli", path=sysconfig.get_path("scripts")) or "tpcgen-cli"
    # Iceberg can only adopt files without field IDs.
    options = ["--scale-factor", f"{scale:g}", "--field-ids", "false", "--output-dir", str(root)]
    subprocess.run([program, benchmark, "parquet", *options], check=True)
    for file in root.glob("*.parquet"):
        (root / file.stem).mkdir()
        file.rename(root / file.stem / file.name)
    # Generator metadata, not a table that the queries use.
    shutil.rmtree(root / "dbgen_version", ignore_errors=True)


def _download_hits(root: Path, scale: float) -> None:
    (root / "hits").mkdir()
    files = max(1, round(HITS_FILES * scale))
    for i in range(files):
        print(f"Downloading ClickBench file {i + 1} of {files}", file=sys.stderr)
        raw = download(HITS.format(i), home() / "downloads" / f"hits_{i}.parquet")
        _add_types(raw, root / "hits" / raw.name)
        raw.unlink()


def _add_types(source: Path, target: Path) -> None:
    """Upstream stores dates and times as integers and text as bytes. Write the real types."""
    file = pq.ParquetFile(source)
    writer = None
    for group in range(file.num_row_groups):
        table = file.read_row_group(group)
        for i, field in enumerate(table.schema):
            column = table.column(i)
            if field.name == "EventDate":
                column = column.cast(pa.int32()).cast(pa.date32())
            elif field.name in ("EventTime", "ClientEventTime", "LocalEventTime"):
                column = column.cast(pa.timestamp("s")).cast(pa.timestamp("us"))
            elif pa.types.is_binary(field.type):
                column = column.cast(pa.string())
            elif pa.types.is_int16(field.type):
                column = column.cast(pa.int32())  # Iceberg has no 16-bit integers.
            table = table.set_column(i, field.name, column)
        writer = writer or pq.ParquetWriter(target, table.schema)
        writer.write_table(table)
    writer.close()


def _add_delta(tables: dict[str, Path]) -> None:
    from deltalake import convert_to_deltalake

    for path in tables.values():
        if not (path / "_delta_log").exists():
            convert_to_deltalake(str(path))


def _add_iceberg(root: Path, tables: dict[str, Path]) -> dict[str, str]:
    from pyiceberg.catalog.sql import SqlCatalog

    # Maps each table to its current metadata file. Written last, once every table is ready.
    index = root / "_iceberg.json"
    if not index.exists():
        shutil.rmtree(root / "_iceberg", ignore_errors=True)
        catalog = SqlCatalog("murebench", uri="sqlite:///:memory:", warehouse=root.as_uri())
        catalog.create_namespace("_iceberg")
        locations = {}
        for name, path in tables.items():
            files = sorted(path.glob("*.parquet"))
            table = catalog.create_table(f"_iceberg.{name}", schema=pq.read_schema(files[0]))
            table.add_files([str(file) for file in files])
            locations[name] = table.metadata_location
        index.write_text(json.dumps(locations, indent=2))
    return json.loads(index.read_text())
