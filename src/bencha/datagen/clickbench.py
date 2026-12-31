import shutil
import sys
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from ..storage import home
from .base import DataGenerator

SOURCE = "https://datasets.clickhouse.com/hits_compatible/athena_partitioned/hits_{}.parquet"
FILES = 100
# At a time, because the server is slow for each one. A file takes about 0.6 GB of memory.
DOWNLOADS = 8


class ClickBenchGenerator(DataGenerator):
    """Downloads the data: about 100 million rows in 100 files."""

    has_options = False

    def steps(self, scale: float) -> list[Callable[[Path], None]]:
        return [partial(self.write, number=i) for i in range(FILES)]

    def create(self, root: Path, scale: float, **layout: int | str) -> None:
        with ThreadPoolExecutor(DOWNLOADS) as pool:
            try:
                for _ in pool.map(lambda step: step(root), self.steps(scale)):
                    pass
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise

    def write(self, root: Path, number: int) -> None:
        print(f"Downloading ClickBench file {number + 1} of {FILES}", file=sys.stderr)
        raw = download(SOURCE.format(number), home() / "downloads" / f"hits_{number}.parquet")
        (root / "hits").mkdir(exist_ok=True)
        _add_types(raw, root / "hits" / raw.name)
        raw.unlink()


def download(url: str, target: Path) -> Path:
    """Download url to target once. A partial download never counts as done."""
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".partial")
        # The ClickBench server refuses the default user agent of Python.
        request = urllib.request.Request(url, headers={"User-Agent": "bencha"})
        with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as file:
            shutil.copyfileobj(response, file)
        partial.replace(target)
    return target


def _add_types(source: Path, target: Path) -> None:
    """Upstream stores dates and times as integers and text as bytes. Write the real types."""
    import pyarrow as pa
    import pyarrow.parquet as pq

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
            table = table.set_column(i, field.name, column)
        writer = writer or pq.ParquetWriter(target, table.schema)
        writer.write_table(table)
    writer.close()
