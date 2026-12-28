import os

from ..credentials import aws_login
from ..storage import options
from .spark import SparkSQL


class Sail(SparkSQL):
    """LakeSail's Sail: Spark SQL on a Rust engine, through Spark Connect and without Java."""

    def __init__(self):
        import pysail
        from pysail.spark import SparkConnectServer
        from pyspark.sql.connect.session import SparkSession

        # Failed queries are reported in the result. Without this Sail also logs its own activity.
        os.environ.setdefault("RUST_LOG", "off")
        self.version = pysail.__version__
        self.login: dict[str, str] = {}
        self.server = SparkConnectServer()
        self.server.start()
        host, port = self.server.listening_address
        # Always its own session, because an active one would run the queries on Spark.
        self.session = SparkSession.builder.remote(f"sc://{host}:{port}").create()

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
