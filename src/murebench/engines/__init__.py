"""One file per engine. To add one, write a class with the same methods and list it here.

An engine has a SQLGlot dialect and a version, registers tables, and runs queries.
"""

from .duckdb import DuckDB
from .polars import Polars
from .spark import Spark

ENGINES = {"duckdb": DuckDB, "polars": Polars, "spark": Spark}
