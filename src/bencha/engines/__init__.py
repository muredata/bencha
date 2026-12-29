"""One file per engine. To add one, subclass Engine and list it here."""

from .base import Engine
from .chdb import ChDB
from .databricks_spark import DatabricksSpark
from .datafusion import DataFusion
from .duckdb import DuckDB
from .emr_spark import EmrSpark
from .fabric_spark import FabricSpark
from .polars import Polars
from .quixote import Quixote
from .sail import Sail
from .spark import Spark

ENGINES: dict[str, type[Engine]] = {
    "duckdb": DuckDB,
    "polars": Polars,
    "chdb": ChDB,
    "spark": Spark,
    "sail": Sail,
    "quixote": Quixote,
    "datafusion": DataFusion,
    "fabric_spark": FabricSpark,
    "databricks_spark": DatabricksSpark,
    "emr_spark": EmrSpark,
}
