from . import tpc
from .base import Benchmark


class TPCH(Benchmark):
    query_count = 22

    def queries(self, numbers: list[int], scale: float) -> dict[int, str]:
        queries = {n: tpc.query("tpch", n) for n in numbers}
        if 11 in queries:
            # The spec defines this fraction as 0.0001 / scale. The file has it for scale 1.
            queries[11] = queries[11].replace("0.0001000000", f"{0.0001 / scale:.10f}")
        return queries
