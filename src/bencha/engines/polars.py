from importlib.metadata import version
from importlib.util import find_spec

from ..storage import aws_login, iceberg_options, options
from .base import Engine


class Polars(Engine):
    # Polars has no dialect in SQLGlot. Its SQL follows PostgreSQL.
    dialect = "postgres"

    def __init__(self, config: dict[str, str] | None = None):
        if config:
            raise ValueError("polars takes no config, only POLARS_ variables set before it starts")
        import polars

        self.polars = polars
        self.version = polars.__version__
        self.context = polars.SQLContext()

    @property
    def cores(self) -> int | None:
        return self.polars.thread_pool_size()

    def register(self, name: str, location: str, format: str) -> None:
        if format == "parquet":
            frame = self.polars.scan_parquet(
                f"{location}/*.parquet", storage_options=options(location)
            )
        elif format == "delta":
            frame = self.polars.scan_delta(location, storage_options=options(location))
        else:
            settings = iceberg_options(location)
            # Unlike the other scans, this one can't renew the keys, so it has 15 minutes.
            if keys := aws_login(location):
                settings["s3.access-key-id"] = keys["AWS_ACCESS_KEY_ID"]
                settings["s3.secret-access-key"] = keys["AWS_SECRET_ACCESS_KEY"]
                settings["s3.session-token"] = keys["AWS_SESSION_TOKEN"]
            frame = self.polars.scan_iceberg(location, storage_options=settings)
        # Polars adds up 32-bit integers in 32 bits, and a sum that doesn't fit wraps around without
        # an error. In ClickBench only this column gets that far. Iceberg has no 16-bit integers,
        # which Polars does add up in 64 bits. Casting every column would slow other queries down.
        select = self.polars.selectors
        wide = select.by_name("ResolutionWidth", require_all=False) & select.by_dtype(
            self.polars.Int32
        )
        frame = frame.cast({wide: self.polars.Int64})
        self.context.register(name, frame)

    def reader(self, format: str) -> str | None:
        library = "deltalake"
        if format == "iceberg":
            # Polars plans with PyIceberg when its own plugin is missing.
            library = "polars-iceberg" if find_spec("polars_iceberg") else "pyiceberg"
        return f"{library} {version(library)}"

    def query(self, sql: str):
        return self.context.execute(sql).collect()

    def rows(self, answer) -> list[tuple]:
        return answer.rows()
