from ..storage import is_url
from .base import Engine


class Quixote(Engine):
    # Quixote has no dialect in SQLGlot. It runs the queries as they are written for DuckDB.
    dialect = "duckdb"

    def __init__(self, config: dict[str, str] | None = None):
        import pyarrow
        import quixote

        # With its first array PyArrow loads pandas, if it is there. Do it before the first query.
        pyarrow.array([])
        self.version = quixote.__version__
        # Quixote refuses numbers as text.
        settings = {n: int(v) if v.isdecimal() else v for n, v in (config or {}).items()}
        query_memory_limit = settings.pop("query_memory_limit", None)
        try:
            self.runtime = quixote.Runtime(**settings)
            # A query gets a quarter of the memory by default, but here they run one at a time. The
            # rest is for the answers that are still in use.
            limit = query_memory_limit or self.runtime.memory_limit * 3 // 4
            self.session = quixote.Session(self.runtime, query_memory_limit=limit)
        except (TypeError, ValueError, NotImplementedError) as error:
            raise ValueError(f"Quixote refused the config: {error}") from error

    @property
    def cores(self) -> int | None:
        return self.runtime.cpu_threads

    def register(self, name: str, location: str, format: str) -> None:
        if format != "parquet":
            raise ValueError(f"quixote only reads parquet, not {format}")
        if is_url(location):
            raise ValueError("quixote only reads local or mounted folders, not s3:// or abfss://")
        self.session.register(name, f"{location}/*.parquet")

    def query(self, sql: str):
        return self.session.sql(sql).to_arrow()

    def rows(self, answer) -> list[tuple]:
        return list(zip(*(column.to_pylist() for column in answer.columns), strict=True))

    def close(self) -> None:
        self.session.close()
        self.runtime.close()
