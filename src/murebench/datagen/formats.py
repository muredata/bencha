"""Delta and Iceberg metadata for existing Parquet files.

All formats share the same Parquet files, so a difference between formats comes from the format
and not from the data.
"""

import json
import shutil
from pathlib import Path
from urllib.parse import unquote

import pyarrow.parquet as pq

FORMATS = ("parquet", "delta", "iceberg")


def add_delta(tables: dict[str, Path]) -> None:
    from deltalake import convert_to_deltalake

    for path in tables.values():
        # An interrupted conversion can leave an empty log folder.
        if not any(path.glob("_delta_log/*.json")):
            # Mounted folders, such as the Fabric lakehouse, lack the rename that protects a table
            # from other writers. Nothing else writes to this one.
            convert_to_deltalake(str(path), storage_options={"allow_unsafe_rename": "true"})


def add_iceberg(root: Path, tables: dict[str, Path]) -> dict[str, str]:
    from pyiceberg.catalog.sql import SqlCatalog

    # Maps each table to its current metadata file. Written last, once every table is ready.
    index = root / "_iceberg.json"
    if not index.exists():
        shutil.rmtree(root / "_iceberg", ignore_errors=True)
        catalog = SqlCatalog("murebench", uri="sqlite:///:memory:", warehouse=_url(root))
        catalog.create_namespace("_iceberg")
        locations = {}
        for name, path in tables.items():
            files = sorted(path.glob("*.parquet"))
            table = catalog.create_table(f"_iceberg.{name}", schema=pq.read_schema(files[0]))
            table.add_files([_url(file) for file in files])
            locations[name] = table.metadata_location
        index.write_text(json.dumps(locations, indent=2))
    return json.loads(index.read_text())


def _url(path: Path) -> str:
    # PyIceberg does not decode URLs, so a space has to stay a space and not become %20.
    return unquote(path.as_uri())
