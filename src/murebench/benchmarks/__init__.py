"""One file per benchmark. To add one, subclass Benchmark and list it here.

The data of each benchmark comes from the datagen folder.

The query text is downloaded from pinned upstream versions and is not part of this repository: the
ClickBench licence is non-commercial, and the TPC has its own terms.
"""

from .base import Benchmark
from .clickbench import ClickBench
from .tpcds import TPCDS
from .tpch import TPCH

BENCHMARKS: dict[str, type[Benchmark]] = {"tpch": TPCH, "tpcds": TPCDS, "clickbench": ClickBench}
