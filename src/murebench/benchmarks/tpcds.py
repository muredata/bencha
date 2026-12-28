from . import tpc
from .base import Benchmark


class TPCDS(Benchmark):
    query_count = 99

    def queries(self, numbers: list[int], scale: float) -> dict[int, str]:
        return {n: tpc.query("tpcds", f"tpcds/dsdgen/queries/{n:02}.sql") for n in numbers}
