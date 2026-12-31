import logging
import os
from urllib.parse import urlsplit

from ..spark_storage import CloudStorage
from ..storage import azure_key, is_url
from .base import Engine

MEMORY = "spark.driver.memory"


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

    recorded: tuple[str, ...] = (MEMORY,)  # Spark settings to keep in the result

    def __init__(self, config: dict[str, str] | None = None):
        from pyspark.sql import SparkSession

        self.config = config or {}
        self.before: dict[str, str | None] = {}  # settings to put back in a session that stays
        # On a platform that already has a session, use it.
        self.session = SparkSession.getActiveSession()
        self.owned = self.session is None
        self.storage: CloudStorage | None = None
        if self.owned:
            self.session = self.start()
        else:
            self._configure()
        self.version = self.session.version
        self.java_version = self._java_property("java.version")
        self.settings = {name: self.session.conf.get(name, None) for name in self.recorded}
        if self.owned:
            self.settings[MEMORY] = self._java_memory()

    @property
    def cores(self) -> int | None:
        # All the cores of the workers, or of the machine if it is alone.
        return self.session.sparkContext.defaultParallelism

    def start(self):
        from pyspark.sql import SparkSession

        catalog = "org.apache.spark.sql.delta.catalog.DeltaCatalog"
        session = (
            SparkSession.builder.appName("bencha")
            .config(MEMORY, _default_memory())
            .config("spark.ui.enabled", "false")
            .config("spark.jars.packages", ",".join(self.packages))
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog", catalog)
            # The Parquet files also belong to a Delta table. Allow reading them directly.
            .config("spark.databricks.delta.formatCheck.enabled", "false")
            .config(map=self.config)
            .getOrCreate()
        )
        # Failed queries are reported in the result. Without this Spark also logs each one.
        session.sparkContext.setLogLevel("OFF")
        logging.getLogger("SQLQueryContextLogger").setLevel(logging.CRITICAL)
        return session

    def _java_property(self, name: str) -> str | None:
        try:
            return self.session._jvm.java.lang.System.getProperty(name)
        except Exception:
            return None  # A platform can refuse access to the JVM.

    def _java_memory(self) -> str:
        """Return the memory that Java started with. It stays the same when a session stops."""
        memory = self._java_property(MEMORY) or "1g"
        if self.config.get(MEMORY, memory) != memory:
            self.close()
            raise ValueError(
                f"Java already runs with {MEMORY}={memory}. Restart Python to change it"
            )
        return memory

    def _configure(self) -> None:
        """Change the running session, which refuses the settings that are fixed at startup."""
        from pyspark.errors import PySparkException

        for name, value in self.config.items():
            try:
                before = self.session.conf.get(name, None)
                self.session.conf.set(name, value)
            except PySparkException as error:
                self.close()
                raise ValueError(
                    f"The running Spark session refused {name}: {str(error).splitlines()[0]} "
                    "If it is fixed at startup, set it where the session starts."
                ) from error
            self.before[name] = before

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
        for name, value in self.before.items():
            if value is None:
                self.session.conf.unset(name)
            else:
                self.session.conf.set(name, value)


def _default_memory() -> str:
    """Take 60% of the machine, from 4 GB to 31 GB. Above that Java needs larger pointers."""
    if not hasattr(os, "sysconf"):  # Windows
        return "4g"
    machine = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return f"{min(max(machine * 6 // 10 // 2**30, 4), 31)}g"
