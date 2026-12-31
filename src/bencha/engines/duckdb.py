from ..storage import aws_login, aws_region, azure_account, azure_key, azure_token
from .base import Engine


class DuckDB(Engine):
    dialect = "duckdb"

    def __init__(self, config: dict[str, str] | None = None):
        import duckdb

        self.version = duckdb.__version__
        try:
            self.connection = duckdb.connect(config=config or {})
        except duckdb.Error as error:
            raise ValueError(f"DuckDB refused the config: {error}") from error
        self.renew = None  # a location whose keys expire during a run

    @property
    def cores(self) -> int | None:
        return self.connection.execute("SELECT current_setting('threads')").fetchone()[0]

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
            if keys := aws_login(location):
                self.renew = location
                names = zip(("KEY_ID", "SECRET", "SESSION_TOKEN"), keys.values(), strict=True)
                login = ", ".join(f"{name} '{value}'" for name, value in names)
                secret = f"TYPE s3, {login}, REGION '{aws_region()}'"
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
        extensions = "SELECT extension_version FROM duckdb_extensions() WHERE extension_name = ?"
        [version] = self.connection.execute(extensions, [format]).fetchone()
        return f"{format} extension {version}"

    def query(self, sql: str) -> list[tuple]:
        if self.renew:
            self._sign_in(self.renew)  # less than a millisecond
        return self.connection.execute(sql).fetchall()

    def close(self) -> None:
        self.connection.close()
