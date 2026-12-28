import shutil
import subprocess
import sysconfig
from pathlib import Path

from .base import DataGenerator


class TPCGenerator(DataGenerator):
    """What TPC-H and TPC-DS share. Subclasses name the benchmark for tpcgen-cli."""

    benchmark: str

    def create(self, root: Path, scale: float, *, row_group_mb: int, files: int) -> None:
        program = shutil.which("tpcgen-cli", path=sysconfig.get_path("scripts")) or "tpcgen-cli"
        # Iceberg can only adopt files without field IDs.
        options = ["--scale-factor", f"{scale:g}", "--field-ids", "false"]
        # With --parts, even 1, every table gets its own folder.
        options += ["--row-group-bytes", f"{row_group_mb}MB", "--parts", str(files)]
        command = [program, self.benchmark, "parquet", *options, "--output-dir", str(root)]
        subprocess.run(command, check=True)


class TPCHGenerator(TPCGenerator):
    benchmark = "tpch"


class TPCDSGenerator(TPCGenerator):
    benchmark = "tpcds"

    def create(self, root: Path, scale: float, *, row_group_mb: int, files: int) -> None:
        super().create(root, scale, row_group_mb=row_group_mb, files=files)
        # Generator metadata, not a table that the queries use.
        shutil.rmtree(root / "dbgen_version", ignore_errors=True)
