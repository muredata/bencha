import os
from urllib.parse import urlsplit

from ..storage import aws_credentials, aws_region, azure_account, options
from .base import Engine


class DataFusion(Engine):
    # DataFusion has no dialect in SQLGlot. Its SQL follows PostgreSQL.
    dialect = "postgres"

    def __init__(self, config: dict[str, str] | None = None):
        import datafusion

        self.version = datafusion.__version__
        self.context = datafusion.SessionContext()
        self.renew = None  # a location whose keys expire during a run
        # Names in lower case would not match the columns of ClickBench, such as UserID.
        settings = {"datafusion.sql_parser.enable_ident_normalization": "false"}
        for name, value in (settings | (config or {})).items():
            value = value.replace("'", "''")
            try:
                self.context.sql(f"SET {name} = '{value}'")
            except Exception as error:
                raise ValueError(f"DataFusion refused {name}: {error}") from error

    def register(self, name: str, location: str, format: str) -> None:
        if format != "parquet":
            raise ValueError("datafusion only reads parquet for now")
        if location.startswith(("s3://", "abfss://")):
            self.renew = location
            self._sign_in(location)
        self.context.register_parquet(name, f"{location}/")

    def _sign_in(self, location: str) -> None:
        from datafusion.object_store import AmazonS3, MicrosoftAzure

        url = urlsplit(location)
        if url.scheme == "s3":
            keys = aws_credentials().get_frozen_credentials()
            store = AmazonS3(
                url.netloc,
                region=aws_region(),
                access_key_id=keys.access_key,
                secret_access_key=keys.secret_key,
                session_token=keys.token,
                allow_http=os.environ.get("AWS_ALLOW_HTTP") == "true",
            )
        else:
            login = options(location)
            store = MicrosoftAzure(
                url.username,
                account=azure_account(location),
                access_key=login.get("account_key"),
                bearer_token=login.get("bearer_token"),
                use_fabric_endpoint=url.hostname.endswith(".fabric.microsoft.com"),
            )
        self.context.register_object_store(f"{url.scheme}://", store, url.netloc)

    def query(self, sql: str):
        if self.renew:
            self._sign_in(self.renew)
        return self.context.sql(sql).to_arrow_table()

    def rows(self, answer) -> list[tuple]:
        # Not to_pylist, because it keeps only one of the columns with the same name.
        return list(zip(*(column.to_pylist() for column in answer.columns), strict=True))
