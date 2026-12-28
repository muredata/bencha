from ..storage import azure_account, azure_key, azure_token
from .base import Engine


class DuckDB(Engine):
    dialect = "duckdb"

    def __init__(self):
        import duckdb

        self.version = duckdb.__version__
        self.connection = duckdb.connect()

    def register(self, name: str, location: str, format: str) -> None:
        self._sign_in(location)
        location = location.removeprefix("file://").replace("'", "''")
        if format == "parquet":
            scan = f"read_parquet('{location}/*.parquet')"
        else:
            self.connection.execute(f"INSTALL {format}")
            self.connection.execute(f"LOAD {format}")
            scan = f"{format}_scan('{location}')"
        self.connection.execute(f"CREATE VIEW {name} AS SELECT * FROM {scan}")

    def _sign_in(self, location: str) -> None:
        if location.startswith("s3://"):
            secret = "TYPE s3, PROVIDER credential_chain"
        elif location.startswith("abfss://"):
            account = azure_account(location)
            if key := azure_key(location):
                connection = f"AccountName={account};AccountKey={key}"
                secret = f"TYPE azure, CONNECTION_STRING '{connection}'"
            else:
                token = f"PROVIDER access_token, ACCESS_TOKEN '{azure_token()}'"
                secret = f"TYPE azure, {token}, ACCOUNT_NAME '{account}'"
        else:
            return
        self.connection.execute(f"CREATE OR REPLACE SECRET ({secret})")

    def reader(self, format: str) -> str | None:
        if format == "parquet":
            return None  # part of DuckDB
        extensions = "SELECT extension_version FROM duckdb_extensions() WHERE extension_name = ?"
        [version] = self.connection.execute(extensions, [format]).fetchone()
        return f"{format} extension {version}"

    def query(self, sql: str) -> int:
        return len(self.connection.execute(sql).fetchall())

    def close(self) -> None:
        self.connection.close()
