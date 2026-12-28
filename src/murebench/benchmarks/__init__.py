"""One file per benchmark. To add one, subclass Benchmark and list it here.

The data of each benchmark comes from the datagen folder.

The TPC queries are in the sql folder, under the licence of the TPC. The ClickBench queries are
downloaded from a pinned version, because their licence is non-commercial.
"""

from .base import Benchmark
from .clickbench import ClickBench
from .tpcds import TPCDS
from .tpch import TPCH

BENCHMARKS: dict[str, type[Benchmark]] = {"tpch": TPCH, "tpcds": TPCDS, "clickbench": ClickBench}
