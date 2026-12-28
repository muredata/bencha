"""Delta and Iceberg metadata for existing Parquet files.

All formats share the same Parquet files, so a difference between formats comes from the format
and not from the data.
"""

import json
import shutil
from pathlib import Path

import pyarrow.parquet as pq

FORMATS = ("parquet", "delta", "iceberg")


def add_delta(tables: dict[str, Path]) -> None:
    from deltalake import convert_to_deltalake

    for path in tables.values():
        if not (path / "_delta_log").exists():
            convert_to_deltalake(str(path))


def add_iceberg(root: Path, tables: dict[str, Path]) -> dict[str, str]:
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
            table.add_files([file.as_uri() for file in files])
            locations[name] = table.metadata_location
        index.write_text(json.dumps(locations, indent=2))
    return json.loads(index.read_text())
