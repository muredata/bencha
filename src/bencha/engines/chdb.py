import os

from ..storage import aws_credentials, aws_region, azure_account, azure_key
from .base import Engine


class ChDB(Engine):
    """ClickHouse as a Python library."""

    dialect = "clickhouse"

    # In standard SQL, these have NULL: the rows of an outer join without a match, the subtotals of
    # ROLLUP and the sum of no rows. ClickHouse has zeros and empty texts, unless these are on.
    defaults = {
        "join_use_nulls": "1",
        "group_by_use_nulls": "1",
        "aggregate_functions_null_for_empty": "1",
        "session_timezone": "UTC",
    }

    def __init__(self, config: dict[str, str] | None = None):
        import chdb
        import pandas  # noqa: F401  # chDB would load it during the first query.
        from chdb.session import Session

        self.version = chdb.__version__
        self.tables: dict[str, str] = {}  # the ones on S3
        self.credentials = self.keys = None  # of S3
        self.session = Session()
        for name, value in (self.defaults | (config or {})).items():
            try:
                self.session.query(f"SET {name} = {_text(value)}")
            except Exception as error:
                self.session.close()
                raise ValueError(f"chDB refused the config: {error}") from error

    def register(self, name: str, location: str, format: str) -> None:
        if format != "parquet":
            raise ValueError("Bencha only reads Parquet with chDB for now")
        if location.startswith("s3://"):
            self.credentials = self.credentials or aws_credentials()
            self.keys = self.credentials.get_frozen_credentials()
            self.tables[name] = location
        self._create(name, location)

    def _create(self, name: str, location: str) -> None:
        scan = _scan(location, self.keys)
        self.session.query(f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM {scan}")

    def query(self, sql: str):
        # A view keeps its keys, and some expire during a run.
        if self.credentials and self.keys != (keys := self.credentials.get_frozen_credentials()):
            self.keys = keys
            for name, location in self.tables.items():
                self._create(name, location)
        return self.session.query(sql, "ArrowTable")

    def rows(self, answer) -> list[tuple]:
        import pyarrow as pa

        # By column, because two of them can have the same name.
        columns = []
        for column in answer.columns:
            if pa.types.is_timestamp(column.type):  # The other engines have no time zone in them.
                column = column.cast(pa.timestamp(column.type.unit))
            columns.append(column.to_pylist())
        return list(zip(*columns, strict=True))

    def close(self) -> None:
        self.session.close()


def _scan(location: str, keys=None) -> str:
    """The function of ClickHouse that reads the Parquet files at location."""
    if location.startswith("s3://"):
        bucket, _, path = location.removeprefix("s3://").partition("/")
        host = os.environ.get("AWS_ENDPOINT_URL") or f"https://s3.{aws_region()}.amazonaws.com"
        login = [keys.access_key, keys.secret_key, *([keys.token] if keys.token else [])]
        function, source = "s3", [f"{host}/{bucket}/{path}/*.parquet", *login]
    elif location.startswith("abfss://"):
        container, _, path = location.removeprefix("abfss://").partition("@")
        account = azure_account(location)
        host = location.split("@")[1].split("/")[0].replace(".dfs.", ".blob.")
        source = [f"https://{host}", container, f"{path.partition('/')[2]}/*.parquet"]
        if key := azure_key(location):
            source += [account, key]
        else:
            # With an empty signature, ClickHouse uses the managed identity of the machine. It
            # can't take a token, and without the question mark it only tries Kubernetes.
            source[0] += "?"
        function = "azureBlobStorage"
    else:
        function, source = "file", [f"{location.removeprefix('file://')}/*.parquet"]
    return f"{function}({', '.join(map(_text, source))})"


def _text(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"
