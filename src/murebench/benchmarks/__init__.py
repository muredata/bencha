"""One file per benchmark. To add one, write a class with the same methods and list it here.

A benchmark has a number of queries and returns them in the DuckDB dialect. Its data comes from the
datagen folder.

The query text is downloaded from pinned upstream versions and is not part of this repository: the
ClickBench licence is non-commercial, and the TPC has its own terms.
"""

from .clickbench import ClickBench
from .tpcds import TPCDS
from .tpch import TPCH

BENCHMARKS = {"tpch": TPCH, "tpcds": TPCDS, "clickbench": ClickBench}
