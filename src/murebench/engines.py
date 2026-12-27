"""One small class per engine: name, dialect, version, register a table, run a query."""

import logging
import os


class DuckDB:
    dialect = "duckdb"

    def __init__(self):
        import duckdb

        self.version = duckdb.__version__
        self.connection = duckdb.connect()

    def register(self, name: str, location: str, format: str) -> None:
        if format == "parquet":
            scan = f"read_parquet('{location}/*.parquet')"
        else:
            self.connection.execute(f"INSTALL {format}")
            self.connection.execute(f"LOAD {format}")
            scan = f"{format}_scan('{location.removeprefix('file://')}')"
        self.connection.execute(f"CREATE VIEW {name} AS SELECT * FROM {scan}")

    def query(self, sql: str) -> int:
        """Run the query, fetch the full answer and return its number of rows."""
        return len(self.connection.execute(sql).fetchall())

    def close(self) -> None:
        self.connection.close()


class Polars:
    # Polars has no dialect in SQLGlot. Its SQL follows PostgreSQL.
    dialect = "postgres"

    def __init__(self):
        import polars

        self.polars = polars
        self.version = polars.__version__
        self.context = polars.SQLContext()

    def register(self, name: str, location: str, format: str) -> None:
        if format == "parquet":
            frame = self.polars.scan_parquet(f"{location}/*.parquet")
        elif format == "delta":
            frame = self.polars.scan_delta(location)
        else:
            frame = self.polars.scan_iceberg(location)
        self.context.register(name, frame)

    def query(self, sql: str) -> int:
        return self.context.execute(sql).collect().height

    def close(self) -> None:
        pass


class Spark:
    dialect = "spark"
    packages = (
        "io.delta:delta-spark_4.1_2.13:4.5.0",
        "org.apache.iceberg:iceberg-spark-runtime-4.1_2.13:1.12.0",
    )

    def __init__(self):
        from pyspark.sql import SparkSession

        # On a platform that already has a session, use it and leave its settings alone.
        self.session = SparkSession.getActiveSession()
        self.owned = self.session is None
        if self.owned:
            catalog = "org.apache.spark.sql.delta.catalog.DeltaCatalog"
            self.session = (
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
            self.session.sparkContext.setLogLevel("OFF")
            logging.getLogger("SQLQueryContextLogger").setLevel(logging.CRITICAL)
        self.version = self.session.version

    def register(self, name: str, location: str, format: str) -> None:
        self.session.read.format(format).load(location).createOrReplaceTempView(name)

    def query(self, sql: str) -> int:
        return len(self.session.sql(sql).collect())

    def close(self) -> None:
        if self.owned:
            self.session.stop()


ENGINES = {"duckdb": DuckDB, "polars": Polars, "spark": Spark}
