import logging
import os
from urllib.parse import urlsplit

from ..credentials import azure_key
from ..storage import is_url
from .base import Engine
from .hadoop import CloudStorage


class SparkSQL(Engine):
    """What every engine with the API of Spark shares. Subclasses open the session."""

    dialect = "spark"

    def register(self, name: str, location: str, format: str) -> None:
        self.session.read.format(format).load(location).createOrReplaceTempView(name)

    def query(self, sql: str) -> list[tuple]:
        return self.session.sql(sql).collect()


class Spark(SparkSQL):
    packages = (
        "io.delta:delta-spark_4.1_2.13:4.5.0",
        "org.apache.iceberg:iceberg-spark-runtime-4.1_2.13:1.12.0",
    )

    recorded: tuple[str, ...] = ()  # Spark settings to keep in the result

    def __init__(self):
        from pyspark.sql import SparkSession

        # On a platform that already has a session, use it and leave its settings alone.
        self.session = SparkSession.getActiveSession()
        self.owned = self.session is None
        self.storage: CloudStorage | None = None
        if self.owned:
            self.session = self.start()
        self.version = self.session.version
        self.settings = {name: self.session.conf.get(name, None) for name in self.recorded}

    def start(self):
        from pyspark.sql import SparkSession

        catalog = "org.apache.spark.sql.delta.catalog.DeltaCatalog"
        session = (
            SparkSession.builder.appName("murebench")
            .config("spark.driver.memory", os.environ.get("MUREBENCH_SPARK_MEMORY", "4g"))
            .config("spark.ui.enabled", "false")
            .config("spark.jars.packages", ",".join(self.packages))
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog", catalog)
            # The Parquet files also belong to a Delta table. Allow reading them directly.
            .config("spark.databricks.delta.formatCheck.enabled", "false")
            .getOrCreate()
        )
        # Failed queries are reported in the result. Without this Spark also logs each one.
        session.sparkContext.setLogLevel("OFF")
        logging.getLogger("SQLQueryContextLogger").setLevel(logging.CRITICAL)
        return session

    def register(self, name: str, location: str, format: str) -> None:
        if not self.owned:
            self._sign_in(location)
        elif is_url(location) and not self.storage:  # All the tables are in the same place.
            self.storage = CloudStorage(self.session, location)
        super().register(name, location, format)

    def query(self, sql: str) -> list[tuple]:
        from py4j.protocol import Py4JError, Py4JJavaError

        try:
            if self.storage:
                self.storage.renew()  # a few milliseconds
            return super().query(sql)
        except Py4JJavaError:
            raise  # an answer from Java, so it still runs
        except (Py4JError, OSError) as error:
            if not self.owned:
                raise  # A platform can also refuse some calls.
            raise RuntimeError("Java stopped, often for lack of memory") from error

    def _sign_in(self, location: str) -> None:
        """Pass on the keys, because a running session doesn't see variables set after its start."""
        if location.startswith("abfss://") and (key := azure_key(location)):
            self.session.conf.set(f"fs.azure.account.key.{urlsplit(location).hostname}", key)
        if location.startswith("s3://"):
            for setting, variable in (
                ("fs.s3a.access.key", "AWS_ACCESS_KEY_ID"),
                ("fs.s3a.secret.key", "AWS_SECRET_ACCESS_KEY"),
                ("fs.s3a.session.token", "AWS_SESSION_TOKEN"),
            ):
                if variable in os.environ:
                    self.session.conf.set(setting, os.environ[variable])

    def reader(self, format: str) -> str | None:
        try:
            jvm = self.session._jvm
            if format == "delta":
                return f"delta-spark {jvm.io.delta.package.VERSION()}"
            return f"iceberg-spark {jvm.org.apache.iceberg.IcebergBuild.version()}"
        except Exception:
            return None  # A platform can have its own build, or no JVM access.

    def close(self) -> None:
        if self.owned:
            if self.storage:
                self.storage.close()
            self.session.stop()
