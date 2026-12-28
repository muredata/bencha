import shutil
import subprocess
import sysconfig
from pathlib import Path

from .base import DataGenerator


class TPCGenerator(DataGenerator):
    """What TPC-H and TPC-DS share. Subclasses name the benchmark for tpcgen-cli."""

    benchmark: str

    def create(self, root: Path, scale: float) -> None:
        program = shutil.which("tpcgen-cli", path=sysconfig.get_path("scripts")) or "tpcgen-cli"
        # Iceberg can only adopt files without field IDs.
        options = ["--scale-factor", f"{scale:g}", "--field-ids", "false"]
        command = [program, self.benchmark, "parquet", *options, "--output-dir", str(root)]
        subprocess.run(command, check=True)
        for file in root.glob("*.parquet"):
            (root / file.stem).mkdir()
            file.rename(root / file.stem / file.name)


class TPCHGenerator(TPCGenerator):
    benchmark = "tpch"


class TPCDSGenerator(TPCGenerator):
    benchmark = "tpcds"

    def create(self, root: Path, scale: float) -> None:
        super().create(root, scale)
        # Generator metadata, not a table that the queries use.
        shutil.rmtree(root / "dbgen_version", ignore_errors=True)
