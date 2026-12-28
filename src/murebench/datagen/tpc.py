import shutil
import subprocess
import sysconfig
from pathlib import Path


def create_tpch(root: Path, scale: float) -> None:
    _create("tpch", root, scale)


def create_tpcds(root: Path, scale: float) -> None:
    _create("tpcds", root, scale)
    # Generator metadata, not a table that the queries use.
    shutil.rmtree(root / "dbgen_version", ignore_errors=True)


def _create(benchmark: str, root: Path, scale: float) -> None:
    program = shutil.which("tpcgen-cli", path=sysconfig.get_path("scripts")) or "tpcgen-cli"
    # Iceberg can only adopt files without field IDs.
    options = ["--scale-factor", f"{scale:g}", "--field-ids", "false", "--output-dir", str(root)]
    subprocess.run([program, benchmark, "parquet", *options], check=True)
    for file in root.glob("*.parquet"):
        (root / file.stem).mkdir()
        file.rename(root / file.stem / file.name)
