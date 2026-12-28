import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from ..paths import download, home
from .base import DataGenerator

SOURCE = "https://datasets.clickhouse.com/hits_compatible/athena_partitioned/hits_{}.parquet"
FILES = 100


class ClickBenchGenerator(DataGenerator):
    """Downloads the data: about 100 million rows in 100 files.

    There is only one size. A scale below 1 uses that share of the files.
    """

    max_scale = 1

    def create(self, root: Path, scale: float) -> None:
        (root / "hits").mkdir()
        files = max(1, round(FILES * scale))
        for i in range(files):
            print(f"Downloading ClickBench file {i + 1} of {files}", file=sys.stderr)
            raw = download(SOURCE.format(i), home() / "downloads" / f"hits_{i}.parquet")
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
