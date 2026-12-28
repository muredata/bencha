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
