"""One file per benchmark. To add one, subclass Benchmark and list it here.

The data of each benchmark comes from the datagen folder.

The queries are in the sql folder. NOTICE.txt there tells where they come from and their licences.
"""

from .base import Benchmark
from .clickbench import ClickBench
from .tpcds import TPCDS
from .tpch import TPCH

BENCHMARKS: dict[str, type[Benchmark]] = {"tpch": TPCH, "tpcds": TPCDS, "clickbench": ClickBench}
