import os
from urllib.parse import urlsplit

from ..storage import aws_credentials, aws_region, azure_account, is_url, options
from .base import Engine


class DataFusion(Engine):
    # DataFusion has no dialect in SQLGlot. Its SQL follows PostgreSQL.
    dialect = "postgres"

    def __init__(self, config: dict[str, str] | None = None):
        import datafusion

        self.version = datafusion.__version__
        self.context = datafusion.SessionContext()
        self.location = None  # in cloud storage, where keys can expire during a run
        self.credentials = self.login = None
        # Names in lower case would not match the columns of ClickBench, such as UserID.
        settings = {"datafusion.sql_parser.enable_ident_normalization": "false"}
        for name, value in (settings | (config or {})).items():
            value = value.replace("'", "''")
            try:
                self.context.sql(f"SET {name} = '{value}'")
            except Exception as error:
                raise ValueError(f"DataFusion refused {name}: {error}") from error

    @property
    def cores(self) -> int | None:
        partitions = "SHOW datafusion.execution.target_partitions"
        return int(self.rows(self.context.sql(partitions).to_arrow_table())[0][1])

    def register(self, name: str, location: str, format: str) -> None:
        if format != "parquet":
            raise ValueError(f"datafusion only reads parquet, not {format}")
        if is_url(location):
            self.location = location
            self._sign_in()
        self.context.register_parquet(name, f"{location}/")

    def _sign_in(self) -> None:
        from datafusion.object_store import AmazonS3, MicrosoftAzure

        url = urlsplit(self.location)
        s3 = url.scheme == "s3"
        if s3:
            self.credentials = self.credentials or aws_credentials()
            login = self.credentials.get_frozen_credentials()
        else:
            login = options(self.location)
        if login == self.login:
            return  # A new store would have to open its connections again.
        if s3:
            store = AmazonS3(
                url.netloc,
                region=aws_region(),
                access_key_id=login.access_key,
                secret_access_key=login.secret_key,
                session_token=login.token,
                allow_http=os.environ.get("AWS_ALLOW_HTTP") == "true",
            )
        else:
            store = MicrosoftAzure(
                url.username,
                account=azure_account(self.location),
                access_key=login.get("account_key"),
                bearer_token=login.get("bearer_token"),
                use_fabric_endpoint=url.hostname.endswith(".fabric.microsoft.com"),
            )
        self.context.register_object_store(f"{url.scheme}://", store, url.netloc)
        self.login = login

    def query(self, sql: str):
        if self.location:
            self._sign_in()
        return self.context.sql(sql).to_arrow_table()

    def rows(self, answer) -> list[tuple]:
        # Not to_pylist, because it keeps only one of the columns with the same name.
        return list(zip(*(column.to_pylist() for column in answer.columns), strict=True))
