from .base import Engine


class DuckDB(Engine):
    dialect = "duckdb"

    def __init__(self):
        import duckdb

        self.version = duckdb.__version__
        self.connection = duckdb.connect()

    def register(self, name: str, location: str, format: str) -> None:
        location = location.removeprefix("file://").replace("'", "''")
        if format == "parquet":
            scan = f"read_parquet('{location}/*.parquet')"
        else:
            self.connection.execute(f"INSTALL {format}")
            self.connection.execute(f"LOAD {format}")
            scan = f"{format}_scan('{location}')"
        self.connection.execute(f"CREATE VIEW {name} AS SELECT * FROM {scan}")

    def query(self, sql: str) -> int:
        return len(self.connection.execute(sql).fetchall())

    def close(self) -> None:
        self.connection.close()
