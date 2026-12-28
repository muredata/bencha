"""TPC-H and TPC-DS queries both come from the sql folder. See NOTICE.txt there."""

from pathlib import Path


def query(benchmark: str, number: int) -> str:
    path = Path(__file__).with_name("sql") / benchmark / f"{number:02}.sql"
    return path.read_text(encoding="utf-8")
