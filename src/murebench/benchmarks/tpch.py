from . import tpc
from .base import Benchmark


class TPCH(Benchmark):
    query_count = 22

    def queries(self, numbers: list[int], scale: float) -> dict[int, str]:
        queries = {n: tpc.query("tpch", f"tpch/dbgen/queries/q{n:02}.sql") for n in numbers}
        if 11 in queries:
            # The spec defines this fraction as 0.0001 / scale. Upstream fixes it for scale 1.
            queries[11] = queries[11].replace("0.0001000000", f"{0.0001 / scale:.10f}")
        return queries
