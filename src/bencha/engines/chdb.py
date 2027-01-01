import os
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryFile
from unittest.mock import patch

from ..config import hide_location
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
        import pandas  # noqa: F401  # chDB would load it during the first query.
        from chdb.session import Session

        # chdb.__version__ can be the one of chdb-core, because both packages install that file.
        self.version = version("chdb")
        self.tables: dict[str, str] = {}  # the ones on S3
        self.credentials = self.keys = None  # of S3
        settings = self.defaults | (config or {})
        folder = settings.pop("tmp_path", None)
        self.session = _open(Session, folder) if folder else Session()
        self.settings = {
            "chdb_core": version("chdb-core"),  # the package with ClickHouse itself
            "tmp_path": hide_location(str(_tmp_path(self.session))),
        }
        for name, value in settings.items():
            try:
                self.session.query(f"SET {name} = {_text(value)}")
            except Exception as error:
                self.session.close()
                raise ValueError(f"chDB refused the config: {error}") from error

    @property
    def cores(self) -> int | None:
        threads = self.session.query("SELECT getSetting('max_threads')", "ArrowTable")
        return int(threads.column(0)[0].as_py())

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


def _open(Session, folder: str):
    """Open a session with its temporary files in the folder, which is created if missing.

    chDB ignores the tmp_path of ClickHouse and only follows TMPDIR, which it reads here.
    """
    path = Path(os.path.abspath(os.path.expanduser(folder)))
    try:
        path.mkdir(parents=True, exist_ok=True)
        TemporaryFile(dir=path).close()  # chDB would use another folder without saying so.
    except OSError as error:
        raise ValueError(f"chDB can't write to the tmp_path {folder}: {error}") from error
    with patch.dict(os.environ, {"TMPDIR": str(path)}):
        session = Session()
    if (used := _tmp_path(session)) != path:
        session.close()
        raise ValueError(
            f"chDB already runs with tmp_path={used}. Close its other sessions to change it"
        )
    return session


def _tmp_path(session) -> Path:
    disk = "SELECT path FROM system.disks WHERE name = 'default'"
    return Path(session.query(disk, "TabSeparatedRaw").bytes().decode().strip()).parent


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
