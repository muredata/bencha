import os
from unittest.mock import patch

from ..storage import aws_login, options
from .spark import SparkSQL


class Sail(SparkSQL):
    """LakeSail's Sail: Spark SQL on a Rust engine, through Spark Connect and without Java."""

    def __init__(self, config: dict[str, str] | None = None):
        import pysail
        from pysail.spark import SparkConnectServer
        from pyspark.sql.connect.session import SparkSession

        # Failed queries are reported in the result. Without this Sail also logs its own activity.
        os.environ.setdefault("RUST_LOG", "off")
        self.version = pysail.__version__
        self.login: dict[str, str] = {}
        # Sail only takes settings as variables: execution.batch_size is SAIL_EXECUTION__BATCH_SIZE.
        variables = {
            f"SAIL_{name.replace('.', '__').upper()}": value
            for name, value in (config or {}).items()
        }
        with patch.dict(os.environ, variables):
            self.parallelism = int(os.environ.get("SAIL_EXECUTION__DEFAULT_PARALLELISM", 0))
            try:
                self.server = SparkConnectServer()
            except RuntimeError as error:
                raise ValueError(f"Sail refused the config: {error}") from error
        self.server.start()
        host, port = self.server.listening_address
        # Always its own session, because an active one would run the queries on Spark.
        self.session = SparkSession.builder.remote(f"sc://{host}:{port}").create()

    @property
    def cores(self) -> int | None:
        # Sail doesn't tell, but by default it uses all of them.
        return self.parallelism or os.cpu_count()

    def register(self, name: str, location: str, format: str) -> None:
        # Sail takes the folder of an Iceberg table instead of its metadata file.
        if format == "iceberg":
            location = location.rpartition("/metadata/")[0]
        # Sail reads the AWS and Azure variables, but has no other way to take keys or a token.
        if token := options(location).get("bearer_token"):
            os.environ["AZURE_STORAGE_TOKEN"] = token
        self.login = aws_login(location)
        os.environ.update(self.login)
        super().register(name, location, format)

    def close(self) -> None:
        self.session.stop()
        self.server.stop()
        for name in self.login:  # They expire, and would hide the sign-in from the next run.
            os.environ.pop(name, None)
