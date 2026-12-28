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
