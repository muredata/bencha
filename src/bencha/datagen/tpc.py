import shutil
import subprocess
import sysconfig
from collections import defaultdict
from collections.abc import Callable
from functools import partial
from pathlib import Path

from .base import DataGenerator

FILE_MB = 128
COMPRESSIONS = {"snappy": "SNAPPY", "zstd": "ZSTD(1)"}


class TPCGenerator(DataGenerator):
    """What TPC-H and TPC-DS share. Subclasses name the benchmark and its tables."""

    benchmark: str
    # MB per unit of scale with Snappy, measured at scale 100. Tables that stay small have 0.
    # Zstandard files are about 20% smaller, but every compression gets the same number of files.
    tables: dict[str, float]

    def steps(
        self, scale: float, *, files: int | str, **layout: int | str
    ) -> list[Callable[[Path], None]]:
        return [
            partial(self.write, scale=scale, tables=[table], files=count, part=part, **layout)
            for count, tables in self.tables_by_files(scale, files).items()
            for table in tables
            for part in range(1, count + 1)
        ]

    def create(self, root: Path, scale: float, *, files: int | str, **layout: int | str) -> None:
        # Faster than the steps, because one process shares the cores better.
        for count, tables in self.tables_by_files(scale, files).items():
            self.write(root, scale, tables, count, **layout)

    def write(
        self,
        root: Path,
        scale: float,
        tables: list[str],
        files: int,
        part: int | None = None,
        *,
        row_group_mb: int,
        compression: str,
    ) -> None:
        """Write all the files of the tables, or only one part."""
        program = shutil.which("tpcgen-cli", path=sysconfig.get_path("scripts")) or "tpcgen-cli"
        # Iceberg can only adopt files without field IDs.
        options = ["--scale-factor", f"{scale:g}", "--field-ids", "false"]
        options += ["--row-group-bytes", f"{row_group_mb}MB", "--output-dir", str(root)]
        options += ["--compression", COMPRESSIONS[compression]]
        # With --parts, even 1, every table gets its own folder.
        options += ["--tables", ",".join(tables), "--parts", str(files)]
        if part:
            options += ["--part", str(part), "--no-progress"]
        subprocess.run([program, self.benchmark, "parquet", *options], check=True)

    def tables_by_files(self, scale: float, files: int | str) -> dict[int, list[str]]:
        """Group the tables by their number of files. With auto, files are about FILE_MB each."""
        groups = defaultdict(list)
        for table, size in self.tables.items():
            count = max(1, round(size * scale / FILE_MB)) if files == "auto" else files
            groups[count].append(table)
        return groups


class TPCHGenerator(TPCGenerator):
    benchmark = "tpch"
    tables = {
        "lineitem": 230,
        "orders": 66,
        "partsupp": 43,
        "customer": 13,
        "part": 6.7,
        "supplier": 0.9,
        "nation": 0,
        "region": 0,
    }


class TPCDSGenerator(TPCGenerator):
    benchmark = "tpcds"
    tables = {
        "store_sales": 125,
        "catalog_sales": 100,
        "web_sales": 48,
        "store_returns": 18,
        "inventory": 14,
        "catalog_returns": 12,
        "web_returns": 6.7,
        "customer": 1.4,
        "customer_address": 0.3,
        "call_center": 0,
        "catalog_page": 0,
        "customer_demographics": 0,
        "date_dim": 0,
        "household_demographics": 0,
        "income_band": 0,
        "item": 0,
        "promotion": 0,
        "reason": 0,
        "ship_mode": 0,
        "store": 0,
        "time_dim": 0,
        "warehouse": 0,
        "web_page": 0,
        "web_site": 0,
    }
