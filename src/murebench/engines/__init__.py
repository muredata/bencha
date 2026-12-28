"""One file per engine. To add one, subclass Engine and list it here."""

from .base import Engine
from .duckdb import DuckDB
from .polars import Polars
from .spark import Spark

ENGINES: dict[str, type[Engine]] = {"duckdb": DuckDB, "polars": Polars, "spark": Spark}
