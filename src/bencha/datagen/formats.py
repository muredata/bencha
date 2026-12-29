"""Delta and Iceberg metadata for existing Parquet files.

All formats share the same Parquet files, so a difference between formats comes from the format
and not from the data.
"""

import json

from ..storage import NO_PYICEBERG, aws_login, filesystem, iceberg_options, is_url, options

FORMATS = ("parquet", "delta", "iceberg")


def add_delta(tables: dict[str, str]) -> None:
    from deltalake import convert_to_deltalake

    for location in tables.values():
        # Not only the folder, because an interrupted conversion can leave it empty.
        if not filesystem(location).exists(f"{location}/_delta_log/00000000000000000000.json"):
            # Mounted folders, such as the Fabric lakehouse, lack the rename that protects a table
            # from other writers. Nothing else writes to this one.
            storage_options = {"allow_unsafe_rename": "true", **_delta_options(location)}
            convert_to_deltalake(location, storage_options=storage_options)


def _delta_options(location: str) -> dict[str, str]:
    return {**options(location), **aws_login(location)}


def format_version(location: str, format: str) -> str | None:
    """Return the Iceberg format version or the Delta protocol of a table."""
    if format == "iceberg":
        return str(json.loads(filesystem(location).cat_file(location))["format-version"])
    if format == "delta":
        from deltalake import DeltaTable

        protocol = DeltaTable(location, storage_options=_delta_options(location)).protocol()
        return f"reader {protocol.min_reader_version}, writer {protocol.min_writer_version}"
    return None


def add_iceberg(root: str, tables: dict[str, str]) -> dict[str, str]:
    import pyarrow.parquet as pq

    try:
        from pyiceberg.catalog.sql import SqlCatalog
    except ImportError as error:
        raise ValueError(NO_PYICEBERG) from error

    files = filesystem(root)
    # Maps each table to its current metadata file. Written last, once every table is ready.
    index = f"{root}/_iceberg.json"
    if not files.exists(index):
        if files.exists(f"{root}/_iceberg"):
            files.rm(f"{root}/_iceberg", recursive=True)
        # Spark in Fabric needs the scheme. Not as_uri, because readers don't undo its escapes.
        base = root if is_url(root) else f"file://{root}"
        catalog = SqlCatalog(
            "bencha", uri="sqlite:///:memory:", warehouse=base, **iceberg_options(root)
        )
        catalog.create_namespace("_iceberg")
        locations = {}
        for name, location in tables.items():
            parquet = sorted(f for f in files.ls(location, detail=False) if f.endswith(".parquet"))
            with files.open(parquet[0]) as file:
                table = catalog.create_table(f"_iceberg.{name}", schema=pq.read_schema(file))
            table.add_files([f"{base}/{name}/{file.rpartition('/')[2]}" for file in parquet])
            locations[name] = table.metadata_location
        files.pipe_file(index, json.dumps(locations, indent=2).encode())
    return json.loads(files.cat_file(index))
